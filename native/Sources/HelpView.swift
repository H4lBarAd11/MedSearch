// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import SwiftUI

struct HelpView: View {
    @Bindable var model: SearchModel
    @State private var italian = false
    @State private var hide = false

    private struct Guide { let welcome, purpose, start, dismiss: String; let sections: [(icon: String, title: String, steps: [String])]; let notes: [String] }

    #if os(macOS)
    private static let en = (click: "Click", press: "click", bar: "at the bottom of the window", sources: "beside Search")
    private static let it = (click: "Clicca", press: "clic", bar: "in basso nella finestra", sources: "accanto a Search")
    #else
    private static let en = (click: "Tap", press: "tap", bar: "at the bottom of the screen", sources: "beside Search, or just above the bottom bar")
    private static let it = (click: "Tocca", press: "tocco", bar: "in basso", sources: "accanto a Search, o sopra la barra in basso")
    #endif

    private var guide: Guide {
        italian ? Guide(
            welcome: "Benvenuto su MedSearch", purpose: "Una breve guida per iniziare a cercare nella letteratura medica.", start: "Inizia", dismiss: "Non mostrare più",
            sections: [
                ("key", "Configura la tua chiave API (per le funzioni IA)", [
                    "\(Self.it.click) **Settings** nella barra \(Self.it.bar).",
                    "Scegli **Anthropic** o **OpenRouter** come provider IA e incolla la sua chiave: [console.anthropic.com](https://console.anthropic.com) oppure [openrouter.ai](https://openrouter.ai/keys). Attiva i riassunti e la sintesi IA. Oppure scegli **Local** per un modello gratuito sul tuo computer, senza chiave.",
                    "\(Self.it.click) **Save**. È l’unica chiave necessaria per le funzioni IA."]),
                ("magnifyingglass", "Come cercare", [
                    "Scrivi l’argomento nella barra in alto e premi **Search**.",
                    "\(Self.it.click) il pulsante delle **fonti** \(Self.it.sources) per scegliere i database (PubMed, Cochrane e altri sono gratuiti).",
                    "Tieni **Strict** attivo per risultati mirati; disattivalo per cercare in modo più ampio.",
                    "Per trovare un articolo che conosci già, incolla il suo **DOI**, un link doi.org o il link dell’articolo (anche più DOI insieme)."]),
                ("medsearch.brain", "Funzioni utili", [
                    "**Save** salva una ricerca per rieseguirla con un \(Self.it.press).",
                    "**Explain** spiega qualsiasi articolo in linguaggio semplice.",
                    "**Citations** mostra cosa cita un articolo e da chi è citato.",
                    "**Accesso istituzionale:** aggiungi il proxy della biblioteca universitaria nelle Impostazioni e gli articoli a pagamento a cui la tua istituzione è abbonata si apriranno con le tue credenziali. Selezionalo in **Options** nella barra in basso."])],
            notes: [
                "**L’IA può sbagliare.** Riassunti, sintesi, spiegazioni e assistente possono contenere errori o omettere informazioni. Verifica sempre sugli articoli. Non sono un parere medico.",
                "**Chiavi opzionali:** Scopus, Web of Science, IEEE Xplore, Semantic Scholar e Google Books richiedono una chiave per essere cercati; le chiavi di PubMed, OpenAlex e CORE alzano i loro limiti. Tutto il resto funziona anche senza.",
                "**Scopus e Web of Science:** funzionano solo dalla **rete della tua istituzione**. Da casa, connettiti alla VPN dell’università, oppure chiedi alla biblioteca un “institutional token” Elsevier e inseriscilo nelle Impostazioni. Se vedi un errore 401, sei fuori dalla rete."])
        : Guide(
            welcome: "Welcome to MedSearch", purpose: "A quick setup guide to get you searching the medical literature.", start: "Get started", dismiss: "Don’t show this again",
            sections: [
                ("key", "Set up your API key (for AI features)", [
                    "\(Self.en.click) **Settings** in the bar \(Self.en.bar).",
                    "Pick **Anthropic** or **OpenRouter** as the AI provider and paste its key: [console.anthropic.com](https://console.anthropic.com) or [openrouter.ai](https://openrouter.ai/keys). It enables AI summaries and synthesis. Or pick **Local** for a free model on your own computer, with no key.",
                    "\(Self.en.click) **Save**. That’s the only key you need for the AI features."]),
                ("magnifyingglass", "How to search", [
                    "Type your topic in the bar at the top and press **Search**.",
                    "\(Self.en.click) the **sources** button \(Self.en.sources) to tick the databases you want (PubMed, Cochrane and others are free).",
                    "Keep **Strict** on for focused results; turn it off to search more broadly.",
                    "To find a paper you already know, paste its **DOI**, a doi.org link or the article’s link (several DOIs work too)."]),
                ("medsearch.brain", "Useful features", [
                    "**Save** a search to re-run it later with one \(Self.en.press).",
                    "**Explain** any article for a plain-language breakdown.",
                    "**Citations** shows what a paper cites and what cites it.",
                    "**Institutional access:** add your university’s library proxy in Settings, and paywalled papers your institution subscribes to open through your library login. Pick it under **Options** in the bottom bar."])],
            notes: [
                "**AI can be wrong.** Summaries, syntheses, explanations and the assistant can make mistakes or leave things out. Check them against the papers. They are not medical advice.",
                "**Optional keys:** Scopus, Web of Science, IEEE Xplore, Semantic Scholar and Google Books need a key to be searched; keys for PubMed, OpenAlex and CORE raise their limits. Everything else works without them.",
                "**Scopus & Web of Science:** these only work from your **institution’s network**. From home, connect to your university VPN, or ask your library for an Elsevier “institutional token” and add it in Settings. If you see a 401 error, you’re off-network."])
    }

    var body: some View {
        let g = guide
        NavigationStack {
            Form {
                Section {
                    Pills("Language", selection: $italian, [(false, "English"), (true, "Italiano")])
                    VStack(alignment: .leading, spacing: 4) { Text(g.welcome).font(.title2.bold()).accessibilityAddTraits(.isHeader); Text(g.purpose).foregroundStyle(Color.soft) }
                }
                ForEach(g.sections, id: \.title) { s in
                    Section {
                        ForEach(Array(s.steps.enumerated()), id: \.offset) { i, step in
                            HStack(alignment: .firstTextBaseline, spacing: 10) { Text("\(i + 1)").bold().foregroundStyle(Color.sage).monospacedDigit(); Text(styled(step)) }
                                .accessibilityElement(children: .combine)
                        }
                    } header: { Label { Text(s.title) } icon: { Image(icon: s.icon) } }
                }
                Section { ForEach(g.notes, id: \.self) { Text(styled($0)).font(.callout).foregroundStyle(Color.soft) } }
                Section { Toggle(g.dismiss, isOn: $hide) }
            }
            .formStyle(.grouped).macButtons()
            .navigationTitle("Help")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button(g.start) { model.panel = nil }.macDefaultButton() } }
        }
        .sheetSize(560, 560)
        #if os(macOS)
        .onExitCommand { model.panel = nil }
        #endif
        .onDisappear { if hide { model.post("/onboarding/dismiss", [:]) } }
    }

    private func styled(_ s: String) -> AttributedString { (try? AttributedString(markdown: s)) ?? AttributedString(s) }
}
