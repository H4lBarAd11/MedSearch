<p align="center">
  <img src="docs/readme/banner.svg" alt="MedSearch — the medical literature, sixteen sources at once, with AI summaries, a PDF reader and a research assistant" width="100%">
</p>

MedSearch is an application for macOS and Windows, and for iPhone and iPad (built on your
own Mac, see below), for searching the medical and scientific literature. One question goes to PubMed, Europe PMC, Cochrane, a
clinical-guidelines source, ClinicalTrials.gov, OpenAlex, Crossref, CORE, arXiv, Scopus,
Web of Science, IEEE Xplore and Semantic Scholar, and for books to NCBI Bookshelf, Open
Library and Google Books, at the same time; the answers come back as one list, with the
duplicates removed, the free full text found where it exists, and retracted papers marked
before anyone quotes them. Google Scholar opens beside them with the same search, and so do
the platforms your library subscribes to, such as ClinicalKey and UpToDate.

It is a personal project by [Riccardo Nevoso](https://github.com/H4lBarAd11), built for
the way clinicians and researchers actually search: one window instead of a dozen browser
tabs.

> [!NOTE]
> **A search tool, not a source of medical advice.** MedSearch finds and organises what has
> been published. The AI summaries, the synthesis, Explain and the assistant are aids to reading, and
> they can be wrong: check the paper before relying on anything they say.

<table>
  <tr>
    <td align="center" width="43%"><img src="docs/readme/screenshot-mac.png" alt="MedSearch on macOS 26, in dark mode, showing 105 results for 'awake craniotomy' from all sixteen sources"><br><sub>macOS</sub></td>
    <td align="center" width="43%"><img src="docs/readme/screenshot-windows.png" alt="MedSearch on Windows, in light mode, showing the results for the same search from seven sources"><br><sub>Windows</sub></td>
    <td align="center" width="14%"><img src="docs/readme/screenshot-iphone.png" alt="MedSearch on iPhone, in dark mode, showing 114 results for the same search from all sixteen sources"><br><sub>iPhone</sub></td>
  </tr>
</table>

---

## What it does

**One search, every source.** The sixteen sources are searched in parallel and merged into a
single deduplicated list. Each source reports on its own, so one that fails (a missing key,
an off-campus Scopus) says so in a dialog and the others' results still arrive. Europe PMC
brings the preprint servers (medRxiv, bioRxiv and others) and the full text of its
open-access papers; OpenAlex, Crossref and CORE reach beyond medicine. Google Scholar can't
be searched by another program, so *Search Google Scholar*, in the Databases panel, opens
it in its own window with the search and years filled in.

**Search by author or institution.** Under *Options*, type an author or an institution and
pick it from OpenAlex's suggestions, which show each person's institution, number of papers
and ORCID. OpenAlex then finds exactly that person or institution (an institution with its
institutes); the other databases match the name as written, with the ORCID where they keep
one, so they miss papers that spell it differently. A name that isn't picked is searched as
typed. With either set, the search box can be left empty to list everything by them; each
one in use shows as a chip beside the search bar, and saved searches keep them. A database
that keeps no authors or no institutions says so and is left out of such a search.

**Languages.** Also under *Options*, add a language and every search finds only papers and
books in English and that language, English first, until the languages are removed again; a
chip beside the search bar shows the ones in use. The databases that can be asked for a
language are asked. Web of Science, Crossref, CORE, arXiv, IEEE Xplore and Semantic Scholar
can't be, so they say so above their results and leave out only what they say is in another
language.

**Search by DOI.** Paste a DOI, a doi.org link or a link to the article, or several DOIs at
once, and each ticked source looks those papers up by DOI. Years, Strict, author,
institution and languages don't apply. A paper none of them has is shown from Crossref, and a DOI that
nobody knows is reported.

**Guidelines.** A *Guidelines* source finds national and society guidelines indexed in
PubMed, NICE's and WHO's among them (they are kept on NCBI Bookshelf), and the *Guidelines*
panel opens a country's official body directly (SNLG, NICE, ECRI, AWMF, HAS and others) with
the search already filled in where the site allows it.

**Books and chapters.** Three databases find books: **NCBI Bookshelf** (StatPearls,
GeneReviews, health technology assessments and many more, free to read), **Open Library**
(the Internet Archive's catalogue) and **Google Books** (with a free key). OpenAlex and
Crossref return books and chapters too. Each is tagged *Book*, with the ways to a copy it
has: *Read on Bookshelf*, *Read free* for a book in the public domain, *Borrow* for one Open
Library lends (for an hour or two weeks, with a free Internet Archive account), *Preview*
for the pages a publisher allows on Google Books, *DOI (via library)* for one your library
may hold, *Get it at* your library, which opens your library's own page for it, and *Find
in a library*, which looks it up in WorldCat, the shared catalogue of libraries worldwide. A book is called free only when there is a copy of it to read, never
for a web page about it. *Book* is also a choice in the study-type filter.

**What a result tells you.** Study design (meta-analysis, systematic review, RCT, …),
journal and year, journal quartile for the major journals, citation count, and a
retraction or expression-of-concern warning above the title. The list can be filtered by
study type, by free full text and by quartile, and reordered by relevance or recency.

**Reading the paper.** Open-access PDFs open in a built-in viewer with zoom, fit-to-width
and save. Free copies are found through Unpaywall and OpenAlex. With a library proxy set,
paywalled papers your institution subscribes to open through your library login, in a
browser window inside the app that remembers the login.

**AI, if you want it.** With a Claude or OpenRouter key, or a free model on your own
computer, iPhone or iPad: a one-line takeaway on every result, a
streamed synthesis across all of them, an *Explain* for any single paper, and a research
assistant that answers from the papers on screen and cites them by number. The *AI* tab in
the bottom bar has the switch that turns all of it off, what it has cost this month, and a
monthly limit.

**Citations and export.** A citation graph for any paper: what it cites, and what cites it,
gathered from PubMed, Scopus, OpenAlex and OpenCitations. Export to Markdown, BibTeX or RIS,
or straight into Zotero: through the Zotero app when it is open, or with a free Zotero key
in Settings without it (on iPhone, always this way). A chapter goes as a chapter of its
book, with the book's title, editors and publisher, and a whole book as a book. On a Mac
the exported files are kept inside MedSearch, and *Show in Finder* opens them; on Windows
they go to `medsearch_exports` in your user folder; on iPhone, to a folder you pick once in
Files, such as Downloads.

**Light or dark.** *Settings ▸ Appearance*: System (following the computer's or the
iPhone's own setting as it changes), Light or Dark.

**From the menu bar.** MedSearch keeps an icon in the macOS menu bar, or by the clock on
Windows: a quick search from anywhere, your recent searches, and the default source for
quick searches. Closing the window leaves it there; *Quit* (or ⌘Q on a Mac) ends it.
Settings can open it at login, window closed, ready in the menu bar or by the clock.

**Keyboard and accessibility.** On a Mac, the Search and AI menus do from the keyboard what
the buttons do (⌘S saves a search, ⌘E exports, ⇧⌘S writes a synthesis); article windows
take ⌘[, ⌘] and ⌘R, and the PDF view ⌘+, ⌘− and ⌘0. On Windows, Ctrl+W closes the window
you're in. VoiceOver can jump from paper to paper by heading and says when a search, an
explanation or an answer is ready; the largest text sizes fit on the screen, and with
Increase Contrast on, coloured words are darker.

---

## Install (macOS)

For macOS 12 Monterey or later, on Intel or Apple silicon. Nothing else is needed: the
app carries its own Python.

1. Download **`MedSearch-<version>-mac.dmg`** from the
   [latest release](https://github.com/H4lBarAd11/MedSearch/releases/latest). On macOS 26
   or later with Apple silicon, download **`MedSearch-<version>-mac26.dmg`** instead: the
   same MedSearch, made for macOS 26 and drawn by macOS itself.
2. Open it and drag **MedSearch** onto **Applications**.
3. Open MedSearch from Applications.

The first time, macOS says it cannot verify the developer, because MedSearch is not
signed with a paid Apple certificate. Once, and only for this download:

- **macOS 15 Sequoia and later:** press **Done**, then open **System Settings ▸ Privacy &
  Security**, scroll down to the message about MedSearch and press **Open Anyway**.
- **macOS 12 to 14:** right-click MedSearch in Applications ▸ **Open** ▸ **Open**.

On macOS 15 and later, MedSearch may also ask to *find devices on local networks*. Either
answer works: searching, the PDF reader and the AI never need it. Allow it only if you open
articles from an address on a hospital or university intranet.

On macOS 26 with Apple silicon, the other MedSearch offers to move to the one made for
macOS 26, once (and from *Settings ▸ Move to the new MedSearch* at any time). Moving keeps
your settings, history, saved searches, API keys and remembered library sign-ins; exports
saved in MedSearch go to a *MedSearch exports* folder in Downloads.

## Install (Windows)

For Windows 10 and 11, 64-bit. On most PCs nothing else is needed, and no administrator rights.

1. Download **`MedSearch-<version>-Setup.exe`** from the
   [latest release](https://github.com/H4lBarAd11/MedSearch/releases/latest). On a PC with an
   ARM processor (a Surface or another Copilot+ PC with Snapdragon, for example), download
   **`MedSearch-<version>-Setup-arm64.exe`** instead. The other one runs there too, under
   Windows' emulation, but more slowly.
2. Run it. MedSearch is installed for you alone, with an entry in the Start menu and, unless
   you untick it, an icon on the Desktop.

The first time, Windows warns that it *protected your PC*, because MedSearch is not signed
with a paid certificate. Press **More info ▸ Run anyway**, once. Setup also installs
Microsoft's WebView2, which draws MedSearch's window, on the rare PC that lacks it. The ARM
Setup also needs Microsoft's .NET Desktop Runtime. If the PC doesn't have it, Setup downloads
it and installs it first. This is the one step that asks for an administrator, and only
the first time.

## On your iPhone or iPad (build it yourself)

MedSearch also runs on iPhone and iPad, with the same engine, but it is not on the App
Store. You build it on your Mac, signed with your own Apple ID: a free one is enough. On
iOS and iPadOS 26 and later it is the app made for them, as on the Mac; before 26, the
earlier app with the system's own bars.

You need a Mac with **Xcode** (free, from the App Store, opened once), **Python 3.12 or
newer** ([python.org](https://www.python.org/downloads/macos/); the app is tested with
3.14), and your iPhone or iPad with a cable. For iOS 26 and later, Xcode 26 or later, and
**XcodeGen** and **CMake** too: with [Homebrew](https://brew.sh), `brew install xcodegen cmake`.

1. In Xcode › Settings › Accounts, press **+** and add your Apple ID.
2. On the iPhone, turn on Settings › Privacy & Security › **Developer Mode** (it restarts).
   Plug it into the Mac, unlock it and tap **Trust**.
3. In a Terminal:

   ```bash
   git clone https://github.com/H4lBarAd11/MedSearch.git
   cd MedSearch
   ios/build-for-my-iphone.sh
   ```

   The first run takes a few minutes. It finds your team and your iPhone, builds the app,
   signs it as yours, installs it and opens it.
4. The first time only, iOS asks you to trust your own apps: Settings › General ›
   **VPN & Device Management** › your Apple ID › **Trust**, then tap MedSearch.

A free Apple ID's signing lasts **seven days**. The script also sets up a small job on your
Mac that checks twice a day and, about a day before the signing runs out, asks for Touch ID
and installs the app again (with the iPhone unlocked, on the Mac's Wi-Fi or plugged in).
`ios/build-for-my-iphone.sh --remove-renewal` turns that off. A paid Apple Developer account
makes it a year. Running the script again after a `git pull` installs the new version.

API keys typed on the iPhone are kept in its Keychain.

On iOS 26 and later, an answer the AI is writing goes on while you are in another app,
shown on the lock screen and in the Dynamic Island, where it can be stopped. The model
inside MedSearch pauses there instead (iOS lets no app use the graphics chip in the
background) and goes on when you come back.

## Updates

When MedSearch opens, and each time its window comes back, it checks GitHub for a newer
version and offers **Update now**. The installed app then downloads the new version, puts
it in place of itself and reopens, which takes a few seconds; the offer appears only once
the new version's installers are published. **Later** puts the offer off until the next
day, and *Settings ▸ Check for updates* asks at any time. The prompt shows what the new
version changes, from [`CHANGELOG.md`](CHANGELOG.md).

A new version is released by raising `VERSION`, with its lines added to `CHANGELOG.md`, and
pushing: GitHub then tests the installers, installs and starts each, and publishes them
as a release.

## Command line

MedSearch also works from a terminal. In *Settings ▸ Command line*, **Install** puts a
`medsearch` command on your PATH: in `/usr/local/bin` on a Mac (macOS may ask for your
password), and in your own PATH on Windows (open a new terminal afterwards). It runs the
installed app itself, so it uses the same keys, settings, history, saved searches and AI.
While the app is open the terminal works through it; otherwise it starts the search
engine on its own. Its results never replace the ones in the window.

```bash
medsearch                                    # a search prompt: type words, then show 3, synth, …
medsearch search "glioblastoma temozolomide" -s pubmed,cochrane --from 2020
medsearch show 3                             # the full record and abstract
medsearch open 3 --library                   # in the browser, through your library
medsearch pdf 1-3                            # PDFs in Downloads: open copy, else your library, else Sci-Hub
medsearch cites 2                            # its references, and what cites it
medsearch explain 2 · medsearch synth · medsearch ask "which trials used 5-ALA?"
medsearch export bib 1,4-6 · medsearch zotero
medsearch saved add "gbm" · medsearch saved run 1 · medsearch history · medsearch again 2
medsearch sources --tick pubmed,cochrane · medsearch settings set ncbi · medsearch ai models
```

`pdf` tries what the window tries. On a Mac with the app for macOS 26, papers behind your
library, and sites that give their PDF only to a browser, are fetched by MedSearch's own
hidden browser with the library sign-in it remembers (it starts in the background if it
isn't open). If the library wants you to sign in again, MedSearch shows its sign-in window
once. `--no-library` and `--no-scihub` skip those steps. Before `explain` and `ask`, the
free full texts the AI needs are read as the window reads them.

Numbers refer to the last search's list, which is kept between commands. `--json` prints
results for other programs; progress and problems go to stderr. `medsearch COMMAND --help`
lists each command's options. From source, `python3 cli.py` is the same command.

## Run from source

```bash
git clone https://github.com/H4lBarAd11/MedSearch.git
cd MedSearch
pip install -r requirements.txt
python3 app.py
```

This works on macOS, Windows and Linux; without the native-window library it opens in the
browser instead. Run this way, MedSearch does not update itself: `git pull` brings the new
code. While the installed MedSearch is open, a start from source hands over to it and
exits, so quit that one first.

The installers are built with `packaging/build-mac.sh` and `packaging/build-windows.ps1`
(PyInstaller, and Inno Setup on Windows), and the app made for macOS 26 with
`native/build.sh --app` (Xcode 26 and XcodeGen).

---

## API keys

The free sources need no keys: PubMed, Europe PMC, Cochrane, the guidelines source,
ClinicalTrials.gov, OpenAlex, Crossref, CORE, arXiv, NCBI Bookshelf and Open Library work
out of the box. Keys are added in **Settings** (bottom bar), where each one has a line or
two on how to get it and a link straight to the right page. They never leave the machine:
on macOS they are kept in the **Keychain** (visible in Keychain Access under *MedSearch*,
and revocable from there), on Windows in **Credential Manager** (*Windows Credentials*, as
*MedSearch/…*), and on iPhone and iPad in the device's Keychain, so no key is written to a
file. A key saved by an older version is moved there the next time
MedSearch starts. Where there is neither, they stay in `~/.medsearch/config.json`, which is
readable only by its owner.

On a Mac, macOS asks for the login password when MedSearch stores a key, and may keep
asking when it reads one back — a new Keychain item does not yet name the tool allowed to
read it. `bash scripts/keychain-no-prompt.sh` grants that to Apple's own keychain tool and
to nothing else; run it once, and again after saving a new key. Saving other settings never
touches the Keychain, so it never asks.

| Key | Where to get it | What it unlocks |
|---|---|---|
| **Anthropic (Claude)** | [console.anthropic.com](https://console.anthropic.com) | The AI features: summaries, synthesis, Explain, the assistant |
| **OpenRouter** (alternative to Anthropic) | [openrouter.ai/keys](https://openrouter.ai/keys) | The same AI features, through OpenRouter. Pick it under AI provider in Settings; the models it asks for can be changed to any other model on OpenRouter |
| **Local model** (no key) | [ollama.com](https://ollama.com/download) or [lmstudio.ai](https://lmstudio.ai) | The same AI features, free, from a model on your own computer. See [A free model on your own computer](#a-free-model-on-your-own-computer) |
| **NCBI / PubMed** | [your NCBI account settings](https://account.ncbi.nlm.nih.gov/settings/), *API Key Management* | A higher PubMed rate limit (10 requests a second instead of 3) |
| **Scopus** | [dev.elsevier.com](https://dev.elsevier.com/apikey/manage), *Create API Key* | Scopus as a source |
| **Web of Science** | [developer.clarivate.com](https://developer.clarivate.com) | Web of Science as a source |
| **IEEE Xplore** | [developer.ieee.org](https://developer.ieee.org) | IEEE Xplore as a source (200 calls a day) |
| **Semantic Scholar** | [semanticscholar.org/product/api](https://www.semanticscholar.org/product/api) | Semantic Scholar as a source. Requested with an institutional email address; a key left unused for about 60 days may be removed |
| **Google Books** | [console.cloud.google.com](https://console.cloud.google.com/apis/library/books.googleapis.com): a project with the Books API turned on, then *Credentials ▸ API key*: one line beginning `AIza` | Google Books as a source. Without a key Google answers no searches; the key's daily allowance shows in the Google Cloud console |
| **OpenAlex** | [openalex.org/settings/api](https://openalex.org/settings/api), with a free account | Optional: OpenAlex's own daily allowance, about ten times the small one it shares without a key among everyone on your network |
| **Zotero** | [zotero.org/settings/keys](https://www.zotero.org/settings/keys/new), with *library* and *write* access | Optional: *Send to Zotero* without the Zotero app open, and on iPhone |
| **CORE** | [core.ac.uk/services/api](https://core.ac.uk/services/api) | Optional: more CORE searches a minute |
| **Unpaywall** | any valid email address | Better detection of free full text. It is also given, as the contact they ask apps for, to Crossref, NCBI and Open Library |

> [!IMPORTANT]
> **Scopus and Web of Science answer only from a subscribing institution's network.** They
> authenticate by address as well as by key: off-campus they return *401*. Use the
> institution's VPN, or ask its library for an Elsevier *institutional token*, which has its
> own field in Settings.

## Institutional library access

In **Settings → Institutional libraries**, add your library's proxy address (EZProxy or
OpenAthens). To find it, open any journal article *through your library's website* while
off-campus and copy what appears in front of the publisher's address, for example
`ezproxy.library.example.edu`. Both the host-rewriting kind and a `…?url=` login prefix
work. Several libraries can be saved; the active one is chosen under **Options**.

**Books at your library.** A library can also have a catalogue address for books, its
OpenURL (or link resolver) address; UniTN's is built in. Books and chapters then get a
*Get it at* button with the library's name, which opens the library's own page for the book
in a MedSearch window: whether it has the book or the e-book, and a request or an
interlibrary loan when it hasn't. Without the address there is no button.

**Your library's platforms.** Some of what a library subscribes to can't be searched by
another program: ClinicalKey, AccessMedicine, UpToDate and the like. In **Settings → Library
resources**, tick the ones you have, or add another with its name and the address of one of
its searches, with `{q}` where the words go (search the site for one word, copy the
address, and put `{q}` in place of the word). Each gets a *Search* button at the bottom of
the Databases panel, which opens it through your library, in a MedSearch window, with your
search filled in.

Papers then show **DOI (via library)**, which opens them in a browser window inside
MedSearch that carries your library login, so subscribed papers load directly. A site's
own PDF button there opens the PDF in another MedSearch window, still signed in; a PDF the
site sends as a file is saved to Downloads and opened in Preview (on Windows, in your PDF
app), and any other file is saved there and shown in the Finder (or Explorer).

Tick **Remember sign-in** under a library and MedSearch keeps the username and password
you type on its login page in the **Keychain** (under *MedSearch sign-in*), or on Windows in
**Credential Manager**. The next time
that page opens, the form is filled and sent for you, once; if it comes back, it is filled
and left for you. The sign-in is filled only on an https page of the library's own domain,
shown under the box (`unitn.it` for UniTN), and unticking the box deletes it. The box
starts unticked: on a computer that several people share, a saved sign-in would sign every
one of them in as the first.

## What the AI costs

The AI features talk to Anthropic by default. In **Settings ▸ AI provider** they can use a
free model of your own (below), or talk to OpenRouter instead: both answer the same requests, and the key of the provider picked is the
one that is used, while the other key, if there is one, stays saved. Under OpenRouter the
two models MedSearch asks for can be changed to any other model on OpenRouter.

The one-line summaries use the smallest Claude model, the assistant reuses a cached,
trimmed context from one question to the next, and every answer is capped. A typical
conversation with the assistant costs a few cents.

### A free model on your own computer

Under **Settings ▸ AI provider ▸ Local**, the AI features use a model that runs on your
computer, or on another one of yours. There is no key and nothing to pay.

**In MedSearch** (on a Mac, on Windows, and on iPhone and iPad): no other app is needed.

1. In Settings, pick **Local**, then **In MedSearch**.
2. Press **Download** next to a model. MedSearch suggests the one that suits your
   computer's memory: Qwen3.5 4B (3 GB) for 8 GB, Qwen3.5 9B (5.7 GB) for 16 GB, Qwen3 14B
   (9 GB) for 32 GB; an iPhone or iPad suggests the size it can run. It is downloaded
   once, from Hugging Face, and checked.
3. Pick it, and save.

MedSearch starts the model only while you use AI, and stops it after five idle minutes,
which frees its memory (about 6 GB for Qwen3.5 9B). The model runs with no network: it
answers only MedSearch, on this computer, and on a Mac it runs in a sandbox that blocks
the internet.

A Qwen3.5 model reads up to 32,000 tokens at once, as far as the memory allows: enough for
a whole paper, which takes it a minute or two. With a local model, Explain and the
assistant read the whole paper when it is free (on PubMed Central, or as a free PDF),
not just the abstract. In the app for macOS 26 and on iPhone and iPad, that includes
free PDFs from journals that first check for a robot, such as the Journal of
Neurosurgery: MedSearch opens them in a browser you don't see.

**Ollama or LM Studio**, if you already use one:

1. Install [Ollama](https://ollama.com/download) or [LM Studio](https://lmstudio.ai), and
   download a model in it. In LM Studio, also turn its server on.
2. In MedSearch's Settings, pick **Local**, then **Ollama or LM Studio**. The address is
   already right for Ollama (`http://localhost:11434`); for LM Studio it is
   `http://localhost:1234`.
3. Pick the model from the list, and save.

Other servers that speak OpenAI's language, such as llama.cpp and vLLM, work too if they
ask for no key. On an iPhone or iPad, give the address of your computer, with the model's
server open to your network. Over [Tailscale](https://tailscale.com), the computer's
Tailscale address or name works too, from anywhere.

> [!NOTE]
> A local model is slower, so the one-line summaries of a long result list can take several
> minutes, and a small model makes more mistakes. If the results are too much for it to read
> at once, MedSearch says so rather than answering from part of them, whenever the server
> makes that possible (Ollama does; in LM Studio, load the model with enough context first).

**The AI tab in the bottom bar** has the switch that turns the AI features on or off and
shows what they have actually cost this month, counted from the token usage each reply
reports, broken down by what was asked of it. A **monthly limit** can be switched on beside
it: once the month's spending reaches it, the AI features stop and say so, and searching
carries on untouched (a limit of $0 means no AI at all). Local models cost nothing, so
the limit doesn't apply to them. For a limit that MedSearch itself
cannot exceed, give the machine its own API key in its own Anthropic console workspace and
set the spend limit there. When OpenRouter is the provider in use, the figure counted is
the one OpenRouter itself reports for each call.

## Privacy

Everything runs on your machine. Searches, keys, history and saved searches stay in
`~/.medsearch/` (on Windows, `.medsearch` in your user folder; on iPhone and iPad, inside
the app). The only traffic out is to the literature services you search (including
OpenAlex, for the suggestions while you type an author or institution, WorldCat when you
look for a book in a library, and your library's catalogue when you ask it for a book), to
Zotero when you send results there with a Zotero key, to GitHub to check for a new version,
and, with AI on, to the Anthropic API, or to OpenRouter instead when that is the provider
in use. With a local model the AI's text stays on your computer, or goes only to the
server you named in your own network: MedSearch refuses internet addresses and Ollama's
online models. Downloading a model for **In MedSearch** contacts Hugging Face, where its
makers publish it. The email address set for Unpaywall goes to Unpaywall, Crossref, NCBI and Open
Library, as the contact they ask apps for, and nowhere else.

---

## Project layout

```
MedSearch/
├── app.py                    the backend (Flask) and the native window
├── cli.py                    the `medsearch` command line, on the same engine
├── statusbar.py, tray.py     the macOS menu bar item, and its Windows twin by the clock
├── appmenu.py                what both menus offer
├── splash.py, splash_win.py  the splash, drawn on each system
├── secrets_store.py          the keys: Keychain, or Credential Manager (wincred.py)
├── signins.py                library sign-ins, remembered and filled in
├── article_windows.py        article windows' new tabs and downloads
├── secitem.py                the Keychain items that iCloud Keychain syncs (iOS, and a signed Mac build)
├── native/                   the app made for macOS 26 and iOS 26 (SwiftUI) around the same engine
├── ios/                      the earlier iPhone and iPad app, and build-for-my-iphone.sh,
│                             which builds either one signed as yours
├── templates/index.html      the page
├── static/css, static/js     its style and behaviour
├── static/fonts, vendor/     DM Sans (OFL) and PDF.js, bundled so it works offline
├── tests/                    pytest suite  (pip install -r requirements-dev.txt)
├── scripts/make-readme-art.py  draws the README banner and the social preview from the app's own style
├── render_icon.py            draws the app icon's artwork (icon.icns and icon.ico)
├── render_menubar_icon.py    draws the menu bar glyph's variants (menubar_icon.png)
├── packaging/                the installers: build spec, build scripts, Windows Setup
├── .github/workflows/        builds, checks and publishes the installers
├── CHANGELOG.md              what each version changed (shown in the update prompt)
└── VERSION                   what the update check compares
```

---

## Troubleshooting

**Scopus or Web of Science return 401.** You are off the institution's network: use its VPN,
or add an Elsevier institutional token in Settings.

**A PDF opens in a browser window instead of the viewer.** The link leads to a publisher's
page rather than to a PDF file. MedSearch opens it in its own browser window, where your
library login applies.

**PubMed answers with HTTP 429.** Too many requests: add a free NCBI key in Settings.

**OpenAlex says its daily allowance is used up.** Without a key, OpenAlex shares one small
daily allowance among everyone on your network, renewed at midnight UTC. A free OpenAlex
key in Settings gives you your own, about ten times larger.

**Semantic Scholar no longer accepts its key (403).** Semantic Scholar removes keys left
unused for about 60 days; request a new one.

**Google Books does not accept its key.** Check that the Books API is turned on in the
Google Cloud project the key belongs to (*APIs & Services ▸ Library ▸ Books API*).

**A Search button opens the platform but not the search.** The platform changed its
search address. Search it for one word, copy the address, and add it again in *Settings ▸
Library resources* with `{q}` in place of the word.

**On Windows the window stays empty.** Microsoft's WebView2 is missing or broken: install
the *WebView2 Runtime* from microsoft.com and open MedSearch again.

**A key doesn't seem to take effect.** Enter it again in Settings and press Save; restart
MedSearch if it still doesn't.

**The iPhone app stops opening after a week.** Its free signing ran out. Run
`ios/build-for-my-iphone.sh` again (or let its renewal do it: the iPhone unlocked, on the
Mac's Wi-Fi or plugged in, when the Mac asks for Touch ID).

**`build-for-my-iphone.sh` finds no iPhone, or no team.** Plug the iPhone in, unlock it
and tap *Trust*; turn on *Developer Mode* in its Settings ▸ Privacy & Security. For the
team, add your Apple ID in Xcode ▸ Settings ▸ Accounts.

**"Externally managed environment" from pip.** Use a virtual environment:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

---

## Open science

MedSearch exists to widen access to the literature, not to gate it. It is free, its source
is open, it looks for the open-access copy first, and it works with the subscriptions its
users already have. Contributions in the same spirit are welcome.

## Licence

**Apache License 2.0.** You may use, study, modify and redistribute it, commercially too,
provided the copyright and licence notices are kept and significant changes are stated. The
licence includes an explicit patent grant. See [`LICENSE`](LICENSE) and
[`NOTICE`](NOTICE).

MedSearch queries literature services on your behalf and does not redistribute their
content. All article data belongs to its publishers and providers, and using those
services is subject to their own terms.

Copyright © 2026 Riccardo Nevoso.
