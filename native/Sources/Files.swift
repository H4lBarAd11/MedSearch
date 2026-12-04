// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import SwiftUI
import UniformTypeIdentifiers

/// Where exports and PDFs go: Downloads on the Mac, a folder picked once in Files on iPhone and iPad.
enum Files {
    private static let mark = "exportsFolder"

    static func remember(_ url: URL) -> Bool {
        guard url.startAccessingSecurityScopedResource() else { return false }
        defer { url.stopAccessingSecurityScopedResource() }
        guard let data = try? url.bookmarkData() else { return false }
        UserDefaults.standard.set(data, forKey: mark)
        return true
    }

    static var picked: URL? {
        guard let data = UserDefaults.standard.data(forKey: mark) else { return nil }
        var stale = false
        return try? URL(resolvingBookmarkData: data, bookmarkDataIsStale: &stale)
    }

    static var ready: Bool {
        #if os(macOS)
        true
        #else
        picked != nil
        #endif
    }

    /// Writes into the folder, never over a file that is there.
    static func write(_ data: Data, _ name: String) throws -> URL {
        #if os(macOS)
        let folder = URL.downloadsDirectory
        #else
        guard let folder = picked, folder.startAccessingSecurityScopedResource() else {
            throw Engine.Failure(text: "The folder picked for exports has gone. Pick it again in Settings.")
        }
        defer { folder.stopAccessingSecurityScopedResource() }
        #endif
        let base = (name as NSString).deletingPathExtension, ext = (name as NSString).pathExtension
        var n = 1
        while true {
            let url = folder.appending(path: n == 1 ? name : "\(base) (\(n)).\(ext)")
            do { try data.write(to: url, options: .withoutOverwriting); return url } catch CocoaError.fileWriteFileExists { n += 1 }
        }
    }

    static func name(_ title: String) -> String {
        let s = title.lowercased().replacingOccurrences(of: "[^a-z0-9]+", with: "_", options: .regularExpression).trimmingCharacters(in: CharacterSet(charactersIn: "_"))
        return (s.isEmpty ? "article" : String(s.prefix(60))) + ".pdf"
    }
}

/// Asks for the folder when there is none, then goes on.
struct FolderPicker: ViewModifier {
    @Bindable var model: SearchModel
    @Binding var asking: Bool
    let then: () -> Void
    func body(content: Content) -> some View {
        content.fileImporter(isPresented: $asking, allowedContentTypes: [.folder]) { r in
            if case .success(let url) = r, Files.remember(url) { then() }
            else if case .failure(let e) = r { model.fail(e.localizedDescription, "Couldn’t use that folder") }
        }
    }
}

struct ExportView: View {
    @Bindable var model: SearchModel
    @State private var format = "md"
    @State private var zotero = "Checking for Zotero…"
    @State private var zoteroReady = false
    @State private var working = false
    @State private var saved: [URL] = []
    @State private var pick = false

    private var indices: JSONValue { model.filtering ? .list(model.shown.map { .number(Double($0.id)) }) : .null }

    var body: some View {
        SheetFrame(title: "Export Results", close: { model.sheet = nil }) {
            Form {
                Section {
                    Text(model.filtering ? "Exports the \(model.shown.count) of \(model.articles.count) results your filters show."
                         : model.articles.count == 1 ? "Exports the 1 result." : "Exports all \(model.articles.count) results.")
                }
                Section {
                    LabeledContent {
                        Button("Send to Zotero") { Task { await send() } }.disabled(!zoteroReady || working)
                    } label: {
                        Text("Send directly to Zotero")
                        Text(zotero)
                    }
                }
                Section("Or save as a file") {
                    Picker("Format", selection: $format) {
                        Text("Markdown report (.md)").tag("md")
                        Text("BibTeX (.bib)").tag("bib")
                        Text("RIS (.ris)").tag("ris")
                        Text("All three formats").tag("all")
                    }
                    .pickerStyle(.inline).labelsHidden()
                    Text(["md": "Readable report with all articles, abstracts and AI summary.", "bib": "Import into Zotero, Mendeley, LaTeX.",
                          "ris": "Compatible with Zotero, EndNote, RefWorks.", "all": "The report, BibTeX and RIS together."][format] ?? "")
                        .font(.footnote).foregroundStyle(Color.soft)
                    if !saved.isEmpty {
                        Label("Saved in \(saved[0].deletingLastPathComponent().lastPathComponent): \(saved.map(\.lastPathComponent).joined(separator: ", "))", systemImage: "checkmark")
                            .foregroundStyle(Color.sage)
                        #if os(macOS)
                        Button("Show in Finder") { NSWorkspace.shared.activateFileViewerSelecting(saved) }
                        #endif
                    }
                }
            }
            .formStyle(.grouped).macButtons()
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Save File") { if Files.ready { Task { await save() } } else { pick = true } }.disabled(working).macDefaultButton() } }
        }
        .sheetSize(540, 520)
        .modifier(FolderPicker(model: model, asking: $pick) { Task { await save() } })
        .task { await check() }
    }

    private func check() async {
        let r = try? await Engine.shared.call("/export/zotero/check")
        zoteroReady = r?["available"].bool ?? false
        if r == nil { zotero = "Couldn’t check Zotero status." }
        else if zoteroReady {
            zotero = r?["via"].string == "web" ? "Adds all results to your online Zotero library, which your Zotero apps sync."
                                               : "Adds all results straight into your Zotero library."
        } else {
            #if os(macOS)
            zotero = "Zotero isn’t running. Open the Zotero desktop app, or add a Zotero API key in Settings."
            #else
            zotero = "Add a Zotero API key in Settings to save results to your Zotero library."
            #endif
        }
    }

    private func send() async {
        working = true
        defer { working = false }
        do {
            let r = try await Engine.shared.call("/export/zotero", .object(["indices": indices]))
            let text = r["message"].string ?? ""
            if r["ok"].bool { zotero = "✓ \(text)" } else { model.fail(text, "Couldn’t send to Zotero") }
        } catch { model.fail(error.localizedDescription, "Couldn’t send to Zotero") }
    }

    /// The engine writes into the app's own folder; the files then move to the user's.
    private func save() async {
        working = true
        defer { working = false }
        do {
            let r = try await Engine.shared.call("/export", .object(["format": .text(format), "indices": indices]))
            guard !r["paths"].strings.isEmpty else { throw Engine.Failure(text: r["error"].string ?? "The export did not finish.") }
            saved = try r["paths"].strings.map { path in
                let from = URL(filePath: path)
                let to = try Files.write(Data(contentsOf: from), from.lastPathComponent)
                try? FileManager.default.removeItem(at: from)
                return to
            }
        } catch { model.fail(error.localizedDescription, "Couldn’t export") }
    }
}
