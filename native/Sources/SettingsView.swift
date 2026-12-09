// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import SwiftUI

struct SettingsView: View {
    @Bindable var model: SearchModel
    @State private var loaded: JSONValue?
    @State private var typed: [String: String] = [:]
    @State private var clear: Set<String> = []
    @State private var provider = "anthropic"
    @State private var mainModel = ""
    @State private var fastModel = ""
    @State private var localURL = ""
    @State private var localModel = ""
    @State private var localModels: [(name: String, label: String)] = []
    @State private var localState = ""
    @State private var localRuns = "medsearch"
    @State private var builtinModel = ""
    @State private var builtin: JSONValue?
    @State private var deleting: JSONValue?
    @State private var email = ""
    @State private var libraries: [Library] = []
    @State private var active = -1
    @State private var on: [String] = []
    @State private var own: [Resource] = []
    @State private var resourceName = ""
    @State private var resourceURL = ""
    @State private var editing: Library?
    @State private var saving = false
    @State private var pick = false
    @State private var folder = Files.picked?.lastPathComponent
    @State private var openAtLogin = false
    @State private var canOpenAtLogin = false
    @State private var checking = false

    var body: some View {
        NavigationStack {
            Form {
                Section("Appearance") {
                    Pills("Appearance", selection: Binding(get: { model.appearance }, set: { model.setAppearance($0) }),
                          [("system", "System"), ("light", "Light"), ("dark", "Dark")])
                }
                ai
                keys
                librarySection
                resourceSection
                #if os(iOS)
                Section {
                    Button(folder == nil ? "Choose a folder…" : "Change folder…") { pick = true }
                } header: { Text("Exports and saved PDFs") } footer: {
                    hint(folder.map { "Saving to **\($0)**, picked in Files." } ?? "No folder chosen yet: pick one in Files, such as Downloads.")
                }
                #endif
                #if os(macOS)
                if model.installed && canOpenAtLogin {
                    Section {
                        Toggle("Open at login", isOn: $openAtLogin)
                    } footer: { hint("MedSearch starts in the menu bar with its window closed, ready for a quick search.") }
                }
                #endif
                Section {
                    Text("This is MedSearch \(model.version).").foregroundStyle(Color.soft)
                    #if os(macOS)
                    if model.installed {
                        Button(checking ? "Checking…" : "Check for updates") {
                            Task { checking = true; await model.checkForUpdate(manual: true); checking = false }
                        }
                        .disabled(checking)
                    }
                    #endif
                }
                #if os(macOS)
                if model.installed { CommandLineSection() }
                if model.installed {
                    Section {
                        Button("Uninstall MedSearch…", role: .destructive) { model.uninstall() }
                    } footer: {
                        hint("Moves the app, its settings, history, saved searches and the web data of its windows to the Trash, and quits. "
                             + "API keys and library sign-ins stay in the Keychain, for a later install.")
                    }
                }
                #endif
            }
            .formStyle(.grouped).macButtons()
            .navigationTitle("Settings")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { model.panel = nil }.macButtons() }
                ToolbarItem(placement: .confirmationAction) { Button("Save") { Task { await save() } }.disabled(saving || loaded == nil).macDefaultButton() }
            }
        }
        .sheetSize(580, 560)
        .task { await load() }
        .sheet(item: $editing) { l in
            LibraryEditor(library: l, isNew: !libraries.contains { $0.id == l.id }) { edited in keep(edited) }.tint(.sage)
        }
        .modifier(FolderPicker(model: model, asking: $pick) { folder = Files.picked?.lastPathComponent })
    }

    private func hint(_ s: String) -> some View {
        Text((try? AttributedString(markdown: s)) ?? AttributedString(s)).font(.footnote).foregroundStyle(Color.soft)
    }

    // ── AI ──
    @ViewBuilder private var ai: some View {
        Section {
            Pills("AI provider", selection: $provider, SearchModel.providers)
        } header: { Text("AI provider") } footer: {
            VStack(alignment: .leading, spacing: 4) {
                hint("Which service the AI features use. Anthropic and OpenRouter answer online and are paid by use; Local is a free model running on a computer of yours. Your saved keys stay saved whichever you pick.")
                hint("Any of them can be wrong or leave things out: check what the AI writes against the papers. It is not medical advice.")
            }
        }
        switch provider {
        case "openrouter":
            key("openrouter_api_key", "OpenRouter API key", "sk-or-v1-…",
                "[Create a key at openrouter.ai](https://openrouter.ai/settings/keys): sign in, add credit under Credits (AI use is paid by the token), then Create API key and copy it. One key opens every model on OpenRouter. MedSearch asks for the two Claude models below; any other model on OpenRouter can be named instead.")
            Section {
                TextField("Long work", text: $mainModel, prompt: Text("anthropic/claude-sonnet-5")).autocorrectionDisabled()
                TextField("One-liners", text: $fastModel, prompt: Text("anthropic/claude-haiku-4.5")).autocorrectionDisabled()
            } header: { Text("OpenRouter models") } footer: {
                hint("The model for the long work (synthesis, Explain, the assistant) and the one for the per-article one-liners, named as OpenRouter names them. Find them at [openrouter.ai/models](https://openrouter.ai/models).")
            }
        case "local" where builtin?["available"].bool ?? false:
            Section {
                Pills("Runs in", selection: $localRuns, [("medsearch", "In MedSearch"), ("server", "Ollama or LM Studio")])
            } header: { Text("Runs in") }
            if localRuns == "medsearch" { builtinModels } else { server }
        case "local":
            server
        default:
            key("anthropic_api_key", "Anthropic API key", "sk-ant-…",
                "[Create a key at console.anthropic.com](https://console.anthropic.com/settings/keys): sign in, add some credit under Billing (AI use is paid by the token), then Create Key and copy it. Switch the AI on or off, and set a monthly spending limit, under AI in the bottom bar.")
        }
    }

    /// The models MedSearch runs itself.
    @ViewBuilder private var builtinModels: some View {
        Section {
            ForEach(builtin?["models"].list ?? [], id: \.self) { m in builtinRow(m) }
        } header: { Text("Model") } footer: {
            #if os(iOS)
            hint("MedSearch downloads the model (Qwen’s, from Hugging Face) once, checks it, and runs it only while you use AI. It runs inside MedSearch and never goes online, so nothing you give it leaves this \(device). If you leave MedSearch while it writes, it pauses and goes on when you come back: iOS lets no app use the \(device)’s graphics chip in the background. Keep MedSearch open while the model downloads. Answers are slower than the paid ones, and a small model makes more mistakes.")
            #else
            hint("MedSearch downloads the model (Qwen’s, from Hugging Face) once, checks it, and runs it only while you use AI. It runs with no network, so nothing you give it leaves this computer. Answers are slower than the paid ones, and a small model makes more mistakes.")
            #endif
        }
        .task(id: downloading) {
            while downloading, !Task.isCancelled {
                try? await Task.sleep(for: .seconds(1))
                await loadBuiltin()
            }
        }
        .alert(deleting.map { "Delete \($0["name"].string ?? "")?" } ?? "", isPresented: Binding(get: { deleting != nil }, set: { if !$0 { deleting = nil } }),
               presenting: deleting) { m in
            Button("Delete", role: .destructive) { if let id = m["id"].string { Task { await loadBuiltin("delete", id) } } }
            Button("Cancel", role: .cancel) {}
        } message: { m in
            Text("It frees \(gb(m["size"].double ?? 0)). To use it again, it has to be downloaded again.")
        }
    }

    private var downloading: Bool {
        (builtin?["models"].list ?? []).contains { ["downloading", "checking"].contains($0["download"]["state"].string ?? "") }
    }

    private func gb(_ n: Double) -> String { String(format: "%.1f GB", n / 1e9) }

    #if os(iOS)
    private var device: String { UIDevice.current.userInterfaceIdiom == .pad ? "iPad" : "iPhone" }
    #endif

    @ViewBuilder private func builtinRow(_ m: JSONValue) -> some View {
        let id = m["id"].string ?? "", have = m["downloaded"].bool, d = m["download"]
        HStack(spacing: 10) {
            Button { builtinModel = id } label: {
                Image(systemName: builtinModel == id ? "checkmark.circle.fill" : "circle")
                    .foregroundStyle(builtinModel == id ? Color.sage : Color.soft)
            }
            .buttonStyle(.plain).touchTarget().disabled(!have)
            .accessibilityLabel(have ? "Use \(m["name"].string ?? "this model")" : "\(m["name"].string ?? "This model"): download it first")
            .accessibilityAddTraits(builtinModel == id ? .isSelected : [])
            VStack(alignment: .leading, spacing: 2) {
                Text(m["name"].string ?? "").bold()
                #if os(iOS)
                // What an app may use on iOS isn't the device's memory: the engine judges it.
                Text(gb(m["size"].double ?? 0) + (m["retired"].bool ? " · no longer offered" : id == builtin?["recommended"].string ? " · best for this \(device)" : ""))
                    .font(.footnote).foregroundStyle(Color.soft)
                #else
                Text("\(gb(m["size"].double ?? 0)) · for \(m["ram"].int ?? 0) GB computers" + (m["retired"].bool ? " · no longer offered" : id == builtin?["recommended"].string ? " · best for this computer" : ""))
                    .font(.footnote).foregroundStyle(Color.soft)
                #endif
                if d["state"].string == "error", let e = d["error"].string { Text(e).font(.footnote).foregroundStyle(Color.caramelDeep) }
            }
            Spacer()
            switch (have, d["state"].string) {
            case (true, _):
                Text("Downloaded").font(.footnote).foregroundStyle(Color.sage)
                Button("Delete") { deleting = m }.buttonStyle(.shaded)
            case (_, "downloading"?):
                let part = (d["done"].double ?? 0) / max(1, d["total"].double ?? 1)
                ProgressView(value: part).frame(width: 80).accessibilityLabel("Downloading \(m["name"].string ?? "the model")")
                Text("\(Int(part * 100))%").font(.footnote).monospacedDigit().foregroundStyle(Color.soft)
                Button("Stop") { Task { await loadBuiltin("stop", id) } }.buttonStyle(.shaded)
            case (_, "checking"?):
                Text("Checking…").font(.footnote).foregroundStyle(Color.soft)
            default:
                Button((d["done"].double ?? 0) > 0 ? "Go on" : "Download") { Task { await loadBuiltin("download", id) } }.buttonStyle(.shaded)
            }
        }
    }

    private func loadBuiltin(_ action: String? = nil, _ id: String = "") async {
        do {
            let r: JSONValue
            if let action { r = try await Engine.shared.call("/ai/builtin/\(action)", .object(["id": .text(id)])) }
            else { r = try await Engine.shared.call("/ai/builtin") }
            if r["ok"] == JSONValue.flag(false), let m = r["message"].string { model.fail(m, "Couldn’t download the model") }
            guard !r["models"].list.isEmpty else { return }
            builtin = r
            let have = r["models"].list.filter { $0["downloaded"].bool }.compactMap { $0["id"].string }
            if !have.contains(builtinModel) {
                let best = r["recommended"].string ?? ""
                builtinModel = have.contains(best) ? best : have.first ?? ""
            }
        } catch { model.fail(error.localizedDescription, "Couldn’t reach the model") }
    }

    @ViewBuilder private var server: some View {
        Section {
                TextField("Server address", text: $localURL, prompt: Text("http://localhost:11434")).autocorrectionDisabled().onSubmit { Task { await findModels() } }
                    #if os(iOS)
                    .textInputAutocapitalization(.never).keyboardType(.URL)
                    #endif
                Picker("Model", selection: $localModel) {
                    if localModels.isEmpty { Text("No model").tag("") }
                    ForEach(localModels, id: \.name) { Text($0.label).tag($0.name) }
                }
                if !localState.isEmpty { Text(localState).font(.footnote).foregroundStyle(Color.caramelDeep) }
                Button("Look for models") { Task { await findModels() } }
            } header: { Text("Local model") } footer: {
                VStack(alignment: .leading, spacing: 4) {
                    hint("Install [Ollama](https://ollama.com/download) or [LM Studio](https://lmstudio.ai), both free, and download a model in it. Ollama answers at `http://localhost:11434`, LM Studio at `http://localhost:1234` once its server is on. On an iPhone or iPad, use the address of your computer, with its server open to the network.")
                    hint("Free, and never online: MedSearch blocks any address on the internet and any online model. Answers are slower than the paid ones, and a small model makes more mistakes.")
                }
            }
            .task { await findModels() }
    }

    private func findModels() async {
        localState = "Looking for models…"
        let asked = localURL.trimmed
        let r = try? await Engine.shared.call("/ai/local/models", .object(["url": .text(asked)]))
        if Task.isCancelled || localURL.trimmed != asked { return }
        let ok = r?["ok"].bool ?? false
        localModels = (r?["models"].list ?? []).compactMap { m in m["name"].string.map { ($0, $0) } }
        // The saved model stays listed while its server is off, so Save doesn't lose it.
        if !localModel.isEmpty, !localModels.contains(where: { $0.name == localModel }) {
            localModels.insert((localModel, ok ? "\(localModel) (not on this server)" : localModel), at: 0)
        }
        if localModel.isEmpty { localModel = localModels.first?.name ?? "" }
        localState = !ok ? r?["message"].string ?? "MedSearch did not answer." : localModels.isEmpty ? "The server is on, but has no downloaded model yet. Download one in its app." : ""
    }

    // ── Keys ──
    @ViewBuilder private var keys: some View {
        key("pubmed_api_key", "NCBI / PubMed API key (optional, higher rate limits)", "",
            "[Open your NCBI account settings](https://account.ncbi.nlm.nih.gov/settings/): sign in (Google, ORCID or your institution work), and under API Key Management press Create an API key.")
        key("scopus_api_key", "Scopus API key", "",
            "[Create a key at dev.elsevier.com](https://dev.elsevier.com/apikey/manage): sign in with an Elsevier account (your university email works best), press Create API Key, give it a name and accept the terms.")
        key("scopus_insttoken", "Scopus institutional token (only if working off-campus)", "optional",
            "Elsevier gives this to institutions, not to people: ask your library, which can request one from Elsevier for your API key. Without it, Scopus works on your institution’s network only.")
        key("wos_api_key", "Web of Science API key", "",
            "[Open the Web of Science Starter API](https://developer.clarivate.com/apis/wos-starter): sign in, register an application with this API (the Free Trial plan: 50 searches a day; your institution may offer more), and copy its key.")
        key("ieee_api_key", "IEEE Xplore API key", "",
            "[Register at developer.ieee.org](https://developer.ieee.org/member/register) and ask for a key for the Metadata Search API. It is free; turning it on can take a few days.")
        key("semantic_scholar_api_key", "Semantic Scholar API key", "",
            "[Fill in Semantic Scholar’s request form](https://www.semanticscholar.org/product/api#api-key-form): it is free, and the key comes by email.")
        key("google_books_api_key", "Google Books API key", "AIza…",
            "[Turn on the Books API in Google Cloud](https://console.cloud.google.com/apis/library/books.googleapis.com): make a project, press Enable, then under Credentials choose Create credentials › API key, and copy it.")
        key("zotero_api_key", "Zotero API key (saves to Zotero without the desktop app, and on iPhone)", "",
            "[Create a key at zotero.org](https://www.zotero.org/settings/keys/new?name=MedSearch&library_access=1&write_access=1): sign in, leave “Allow library access” and “Allow write access” ticked, press Save Key and copy the key it shows.")
        key("openalex_api_key", "OpenAlex API key (optional, ten times more searches a day)", "",
            "[Get a key at openalex.org](https://openalex.org/settings/api): make a free account and copy the key the page shows.")
        key("core_api_key", "CORE API key (optional, more searches a minute)", "",
            "[Register on CORE’s API page](https://core.ac.uk/services/api): the form is free, and the key comes by email.")
        Section {
            TextField("Email", text: $email, prompt: Text("your@email.com")).labelsHidden().autocorrectionDisabled()
                #if os(iOS)
                .textInputAutocapitalization(.never).keyboardType(.emailAddress)
                #endif
        } header: { Text("Email for Unpaywall (open-access lookup)") } footer: {
            hint("Improves free-PDF detection. Without it, fewer papers show a “Read PDF” button (you’ll see “DOI” instead). Any real email works. It is sent only as a contact, which Unpaywall, Crossref, NCBI and Open Library ask apps for.")
        }
    }

    private func key(_ id: String, _ title: String, _ prompt: String, _ help: String) -> some View {
        let masked = loaded?[id].string
        let removing = clear.contains(id)
        let shown = removing ? "Will be removed when you save"
            : masked.map { "✓ Saved (••••\($0.suffix(4))) — type to replace" } ?? (prompt.isEmpty ? "paste the key here" : prompt)
        return Section {
            HStack {
                SecureField(title, text: Binding(get: { typed[id] ?? "" }, set: { typed[id] = $0 }), prompt: Text(shown)).labelsHidden().disabled(removing)
                if masked != nil {
                    Button(removing ? "Keep" : "Remove") { typed[id] = ""; if removing { clear.remove(id) } else { clear.insert(id) } }.buttonStyle(.shadedText)
                        .accessibilityLabel(removing ? "Keep the \(title)" : "Remove the \(title)")
                }
            }
        } header: { Text(title) } footer: { hint(help) }
    }

    // ── Libraries ──
    private var librarySection: some View {
        Section {
            ForEach(Array(libraries.enumerated()), id: \.element.id) { i, l in
                HStack {
                    Button { if l.ready { active = i } } label: {
                        Image(systemName: active == i && l.ready ? "largecircle.fill.circle" : "circle").foregroundStyle(active == i && l.ready ? Color.sage : Color.soft)
                    }
                    .buttonStyle(ShadedPlain(shape: Circle(), reach: 3)).touchTarget().disabled(!l.ready).accessibilityLabel("Use \(l.label)")
                    .accessibilityAddTraits(active == i && l.ready ? .isSelected : [])
                    Text(l.label)
                    Spacer()
                    Text(l.ready ? "✓ ready" : "needs setup").font(.footnote).foregroundStyle(l.ready ? Color.sage : Color.soft)
                    Button(l.ready ? "Edit" : "Set up") { editing = l }.buttonStyle(.shadedText)
                    if !l.predefined {
                        Button("Remove \(l.label)", systemImage: "xmark") {
                            libraries.remove(at: i)
                            if i < active { active -= 1 } else if i == active { active = -1 }
                        }
                        .labelStyle(.iconOnly).buttonStyle(.shadedText).touchTarget()
                    }
                }
            }
            Button("Add another institution…") { editing = Library(id: UUID().uuidString, label: "", url: "", openurl: "") }
        } header: { Text("Institutional libraries") } footer: {
            hint("Pick the library you have access to (also switchable under Options in the bottom bar). UniTN is pre-configured; set up ASUIT or FBK with their proxy address, or add another institution. DOI links then open through that library so subscribed papers load with your access.")
        }
    }

    private func keep(_ l: Library) {
        if let i = libraries.firstIndex(where: { $0.id == l.id }) {
            libraries[i] = l
            if l.ready, active == -1 { active = i }
        } else if l.ready {
            libraries.append(l)
            if active == -1 { active = libraries.count - 1 }
        }
    }

    private var resourceSection: some View {
        Section {
            ForEach(model.resourcePresets) { r in
                Toggle(r.name, isOn: Binding(get: { on.contains(r.id) }, set: { yes in on.removeAll { $0 == r.id }; if yes { on.append(r.id) } }))
            }
            ForEach(own) { r in
                HStack {
                    VStack(alignment: .leading) { Text(r.name); Text(r.url).font(.footnote).foregroundStyle(Color.soft).lineLimit(1).truncationMode(.middle) }
                    Spacer()
                    Button("Remove \(r.name)", systemImage: "xmark") { own.removeAll { $0.id == r.id } }.labelStyle(.iconOnly).buttonStyle(.shadedText).touchTarget()
                }
            }
            TextField("Name", text: $resourceName, prompt: Text("e.g. Thieme MedOne"))
            TextField("Search address", text: $resourceURL, prompt: Text("with {q} where the words go")).autocorrectionDisabled()
                #if os(iOS)
                .textInputAutocapitalization(.never).keyboardType(.URL)
                #endif
            Button("Add your own") { _ = addResource() }
        } header: { Text("Library resources") } footer: {
            hint("Platforms your library subscribes to that can’t be searched from MedSearch. Each ticked one gets a Search button under Search Google Scholar, which opens it through your library with your search filled in. To add another, search it for one word, copy the address, and put {q} in place of the word.")
        }
    }

    private func addResource() -> Bool {
        let name = resourceName.split(whereSeparator: \.isWhitespace).joined(separator: " "), url = resourceURL.trimmed
        if name.isEmpty, url.isEmpty { return true }
        if let problem = Resource.problem(name, url) { model.fail(problem, "Couldn’t add the library resource"); return false }
        own.append(Resource(id: UUID().uuidString, name: name, url: url, own: true))
        resourceName = ""; resourceURL = ""
        return true
    }

    // ── Loading and saving ──
    private func load() async {
        do {
            let s = try await Engine.shared.call("/settings")
            model.take(libraries: s)
            libraries = model.libraries; active = model.activeLibrary
            on = model.resourcesOn; own = model.ownResources
            provider = s["ai_provider"].string ?? model.aiProvider
            mainModel = s["openrouter_model_main"].string ?? ""
            fastModel = s["openrouter_model_fast"].string ?? ""
            localURL = s["local_ai_url"].string ?? ""
            localModel = s["local_ai_model"].string ?? ""
            localRuns = s["local_ai_runs"].string == "server" ? "server" : "medsearch"
            builtinModel = s["local_builtin_model"].string ?? ""
            await loadBuiltin()
            email = s["unpaywall_email"].string ?? ""
            openAtLogin = s["open_at_login"].bool
            canOpenAtLogin = s["can_open_at_login"].bool
            loaded = s
            if provider == "local" { await findModels() }
        } catch { model.fail(error.localizedDescription, "Couldn’t read the settings") }
    }

    private func save() async {
        // A resource typed but not added is added now, or nothing saves.
        guard addResource() else { return }
        saving = true
        defer { saving = false }
        var body: [String: JSONValue] = [:]
        // Blank keeps what is saved.
        for (k, v) in typed where !v.trimmed.isEmpty && !clear.contains(k) { body[k] = .text(v.trimmed) }
        if !email.trimmed.isEmpty { body["unpaywall_email"] = .text(email.trimmed) }
        body["clear"] = .list(clear.map(JSONValue.text))
        body["ai_provider"] = .text(provider)
        if !mainModel.trimmed.isEmpty { body["openrouter_model_main"] = .text(mainModel.trimmed) }
        if !fastModel.trimmed.isEmpty { body["openrouter_model_fast"] = .text(fastModel.trimmed) }
        if provider == "local" {
            body["local_ai_url"] = .text(localURL.trimmed); body["local_ai_model"] = .text(localModel)
            body["local_ai_runs"] = .text(localRuns)
            if !builtinModel.isEmpty { body["local_builtin_model"] = .text(builtinModel) }
        }
        body["institution_proxies"] = .list(libraries.filter(\.ready).map(\.json))
        // An institution of the user's own with no address is dropped, and the picked one's place shifts.
        let kept = libraries.filter { $0.predefined || $0.ready }
        let picked = libraries.indices.contains(active) && libraries[active].ready ? kept.firstIndex { $0.id == libraries[active].id } ?? -1 : -1
        body["active_proxy"] = .number(Double(picked))
        body["library_resources"] = .object(["on": .list(on.map(JSONValue.text)),
                                             "own": .list(own.map { .object(["name": .text($0.name), "url": .text($0.url)]) })])
        if model.installed && canOpenAtLogin { body["open_at_login"] = .flag(openAtLogin) }
        do {
            let r = try await Engine.shared.call("/settings", .object(body))
            guard r["ok"].bool else { throw Engine.Failure(text: r["message"].string ?? "Settings could not be saved.") }
            let s = try await Engine.shared.call("/settings")
            model.take(libraries: s)
            model.keyed = Set(Source.all.filter { src in src.setting.map { s[$0].string != nil } ?? false }.map(\.id))
            model.sources = model.sources.filter { id in Source.all.first { $0.id == id }.map(model.usable) ?? false }
            model.hasAIKey = s["has_ai_key"].bool
            model.aiOn = s["has_ai_key"].bool && s["ai_enabled"] != .flag(false)
            model.aiProvider = s["ai_provider"].string ?? model.aiProvider
            if let warning = r["warning"].string { model.close(then: Notice(title: "Settings saved", text: warning)); return }
            model.panel = nil
            model.say("Settings saved.")
        } catch { model.fail(error.localizedDescription, "Couldn’t save settings") }
    }
}

private struct LibraryEditor: View {
    @State var library: Library
    let isNew: Bool
    let done: (Library) -> Void
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Text("Enter your library’s proxy address so paywalled papers your institution subscribes to open with your access.")
                    Text("**How to find it:** while off-campus, open any journal article *through your library’s website*. Once it loads, look at the browser address bar: your library’s proxy host appears in front of the publisher’s. It is a host like `https://ezp.biblio.unitn.it`, or a login prefix ending in `?url=`, e.g. `https://uni.idm.oclc.org/login?url=`. If unsure, ask your library for the “EZProxy URL.”")
                        .font(.callout).foregroundStyle(Color.soft)
                }
                if !library.predefined { Section("Institution name") { TextField("Name", text: $library.label, prompt: Text("e.g. My University")).labelsHidden() } }
                Section("Proxy address") { address($library.url, "https://ezp.biblio.example.edu") }
                Section {
                    address($library.openurl, "https://example.primo.exlibrisgroup.com/discovery/openurl?institution=…")
                } header: { Text("Catalogue address for books (OpenURL), optional") } footer: {
                    Text("With it, books and chapters get a **Get it at** button: your library’s own page for the book, which says whether it has the book or the e-book and lets you request it.")
                        .font(.footnote).foregroundStyle(Color.soft)
                }
            }
            .formStyle(.grouped).macButtons()
            .navigationTitle(isNew ? "Add an institution" : "Set up \(library.label)")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() }.macButtons() }
                ToolbarItem(placement: .confirmationAction) { Button("Save") { done(library); dismiss() }.macDefaultButton() }
            }
        }
        .sheetSize(520, 460)
    }

    private func address(_ text: Binding<String>, _ prompt: String) -> some View {
        TextField("Address", text: text, prompt: Text(prompt)).labelsHidden().autocorrectionDisabled()
            #if os(iOS)
            .textInputAutocapitalization(.never).keyboardType(.URL)
            #endif
    }
}

#if os(macOS)
/// The `medsearch` command in Terminal: a launcher in /usr/local/bin that runs this app with --cli.
/// Applied at once, not on Save: macOS may ask for the password, and the switch shows what is there.
private struct CommandLineSection: View {
    @State private var state: JSONValue?
    @State private var working = false
    @State private var problem: String?

    var body: some View {
        Section {
            Toggle("medsearch command in Terminal", isOn: Binding(get: { installed }, set: { on in Task { await change(on) } }))
                .disabled(working || state == nil)
            if ours && !installed { Text("It points at another copy of MedSearch: turn it on to point it here.").font(.footnote).foregroundStyle(Color.soft) }
            if let problem { Text(problem).font(.footnote).foregroundStyle(.red) }
        } footer: {
            Text((try? AttributedString(markdown: "Search, read and export from Terminal: type **medsearch** for a shell, or **medsearch --help**. "
                                        + "It shares this app's history, saved searches, settings and keys. "
                                        + "macOS may ask for your password, to put it in /usr/local/bin.")) ?? "")
                .font(.footnote).foregroundStyle(Color.soft)
        }
        .task { state = try? await Engine.shared.call("/command_line") }
    }

    private var installed: Bool { (state?["installed"].bool ?? false) && (state?["current"].bool ?? false) }
    private var ours: Bool { state?["ours"].bool ?? false }

    private func change(_ install: Bool) async {
        working = true
        defer { working = false }
        do {
            let r = try await Engine.shared.call("/command_line", .object(["install": .flag(install)]))
            state = r
            problem = r["ok"].bool ? nil : (r["message"].string ?? "It didn't work.")
        } catch {
            problem = error.localizedDescription
            state = try? await Engine.shared.call("/command_line")
        }
    }
}
#endif
