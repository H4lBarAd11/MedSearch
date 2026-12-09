// Server values come from window.MS (templates/index.html).
let allArticles    = [];

// ── Onboarding ──
const ONBOARD_CONTENT = {
  en: {
    welcome: 'Welcome to <span class="accent">MedSearch</span>',
    purpose: 'A quick setup guide to get you searching the medical literature.',
    closeBtn: 'Get started',
    dismiss: "Don't show this again",
    sections: [
      {
        title: '<svg class=\"ico\" aria-hidden=\"true\"><use href=\"#i-key\"/></svg> Set up your API key (for AI features)',
        steps: [
          '{Click} <strong>Settings</strong> in the bar {window}.',
          'Pick <strong>Anthropic</strong> or <strong>OpenRouter</strong> as the AI provider and paste its key: <a href="https://console.anthropic.com" target="_blank">console.anthropic.com</a> or <a href="https://openrouter.ai/keys" target="_blank">openrouter.ai</a>. It enables AI summaries and synthesis. Or pick <strong>Local</strong> for a free model on your own computer, with no key.',
          '{Click} <strong>Save</strong>. That\'s the only key you need for the AI features.',
        ],
      },
      {
        title: '<svg class=\"ico\" aria-hidden=\"true\"><use href=\"#i-search\"/></svg> How to search',
        steps: [
          'Type your topic in the bar at the top and press <strong>Search</strong>.',
          '{Click} the <strong>sources</strong> button {sourcesWhere} to tick the databases you want (PubMed, Cochrane and others are free).',
          'Keep <strong>Strict</strong> on for focused results; turn it off to search more broadly.',
          'To find a paper you already know, paste its <strong>DOI</strong>, a doi.org link or the article\'s link (several DOIs work too).',
        ],
      },
      {
        title: '<svg class=\"ico\" aria-hidden=\"true\"><use href=\"#i-brain\"/></svg> Useful features',
        steps: [
          '<strong><svg class=\"ico\" aria-hidden=\"true\"><use href=\"#i-star\"/></svg> Save</strong> a search to re-run it later with one {click}.',
          '<strong><svg class=\"ico\" aria-hidden=\"true\"><use href=\"#i-brain\"/></svg> Explain</strong> any article for a plain-language breakdown.',
          '<strong><svg class=\"ico\" aria-hidden=\"true\"><use href=\"#i-cite\"/></svg> Citations</strong> shows what a paper cites and what cites it.',
          '<strong>Institutional access:</strong> add your university\'s library proxy in Settings, and paywalled papers your institution subscribes to open through your library login. Pick it under <strong>Options</strong> in the bottom bar.',
        ],
      },
    ],
    noteAi: '<strong>AI can be wrong.</strong> Summaries, syntheses, explanations and the assistant can make mistakes or leave things out. Check them against the papers. They are not medical advice.',
    note: '<strong>Optional keys:</strong> Scopus, Web of Science, IEEE Xplore, Semantic Scholar and Google Books need a key to be searched; keys for PubMed, OpenAlex and CORE raise their limits. Everything else works without them.',
    note2: '<strong>Scopus &amp; Web of Science:</strong> these only work from your <strong>institution\'s network</strong>. From home, connect to your university VPN, or ask your library for an Elsevier "institutional token" and add it in Settings. If you see a 401 error, you\'re off-network.',
  },
  it: {
    welcome: 'Benvenuto su <span class="accent">MedSearch</span>',
    purpose: 'Una breve guida per iniziare a cercare nella letteratura medica.',
    closeBtn: 'Inizia',
    dismiss: 'Non mostrare più',
    sections: [
      {
        title: '<svg class=\"ico\" aria-hidden=\"true\"><use href=\"#i-key\"/></svg> Configura la tua chiave API (per le funzioni IA)',
        steps: [
          '{Click} <strong>Settings</strong> nella barra {window}.',
          'Scegli <strong>Anthropic</strong> o <strong>OpenRouter</strong> come provider IA e incolla la sua chiave: <a href="https://console.anthropic.com" target="_blank">console.anthropic.com</a> oppure <a href="https://openrouter.ai/keys" target="_blank">openrouter.ai</a>. Attiva i riassunti e la sintesi IA. Oppure scegli <strong>Local</strong> per un modello gratuito sul tuo computer, senza chiave.',
          '{Click} <strong>Save</strong>. È l\'unica chiave necessaria per le funzioni IA.',
        ],
      },
      {
        title: '<svg class=\"ico\" aria-hidden=\"true\"><use href=\"#i-search\"/></svg> Come cercare',
        steps: [
          'Scrivi l\'argomento nella barra in alto e premi <strong>Search</strong>.',
          '{Click} il pulsante delle <strong>fonti</strong> {sourcesWhere} per scegliere i database (PubMed, Cochrane e altri sono gratuiti).',
          'Tieni <strong>Strict</strong> attivo per risultati mirati; disattivalo per cercare in modo più ampio.',
          'Per trovare un articolo che conosci già, incolla il suo <strong>DOI</strong>, un link doi.org o il link dell\'articolo (anche più DOI insieme).',
        ],
      },
      {
        title: '<svg class=\"ico\" aria-hidden=\"true\"><use href=\"#i-brain\"/></svg> Funzioni utili',
        steps: [
          '<strong><svg class=\"ico\" aria-hidden=\"true\"><use href=\"#i-star\"/></svg> Save</strong> salva una ricerca per rieseguirla con un {click}.',
          '<strong><svg class=\"ico\" aria-hidden=\"true\"><use href=\"#i-brain\"/></svg> Explain</strong> spiega qualsiasi articolo in linguaggio semplice.',
          '<strong><svg class=\"ico\" aria-hidden=\"true\"><use href=\"#i-cite\"/></svg> Citations</strong> mostra cosa cita un articolo e da chi è citato.',
          '<strong>Accesso istituzionale:</strong> aggiungi il proxy della biblioteca universitaria nelle Impostazioni e gli articoli a pagamento a cui la tua istituzione è abbonata si apriranno con le tue credenziali. Selezionalo in <strong>Options</strong> nella barra in basso.',
        ],
      },
    ],
    noteAi: '<strong>L\'IA può sbagliare.</strong> Riassunti, sintesi, spiegazioni e assistente possono contenere errori o omettere informazioni. Verifica sempre sugli articoli. Non sono un parere medico.',
    note: '<strong>Chiavi opzionali:</strong> Scopus, Web of Science, IEEE Xplore, Semantic Scholar e Google Books richiedono una chiave per essere cercati; le chiavi di PubMed, OpenAlex e CORE alzano i loro limiti. Tutto il resto funziona anche senza.',
    note2: '<strong>Scopus e Web of Science:</strong> funzionano solo dalla <strong>rete della tua istituzione</strong>. Da casa, connettiti alla VPN dell\'università, oppure chiedi alla biblioteca un "institutional token" Elsevier e inseriscilo nelle Impostazioni. Se vedi un errore 401, sei fuori dalla rete.',
  },
};

let _onboardLang = 'en';

function sourcesAtBottom() {
  return document.documentElement.classList.contains('native-chrome') ||
         window.matchMedia('(max-width: 700px)').matches;
}
function layoutWords(text, lang) {
  const touch = window.matchMedia('(pointer: coarse)').matches;
  const bottom = sourcesAtBottom();
  const w = (lang || 'en') === 'it'
    ? {Click: touch ? 'Tocca' : 'Clicca', click: touch ? 'tocco' : 'clic',
       window: touch ? 'in basso' : 'in basso nella finestra',
       sourcesWhere: bottom ? 'sopra la barra in basso' : 'accanto a Search'}
    : {Click: touch ? 'Tap' : 'Click', click: touch ? 'tap' : 'click',
       window: touch ? 'at the bottom of the screen' : 'at the bottom of the window',
       sourcesWhere: bottom ? 'just above the bottom bar' : 'beside Search'};
  return String(text).replace(/\{(\w+)\}/g, (m, k) => (k in w ? w[k] : m));
}
function emptyHint() {
  return sourcesAtBottom()
    ? 'Type your question in the bar above, pick your sources just above the bottom bar, and press Search.'
    : 'Type your question in the bar above, pick your sources beside it, and press Search.';
}

function renderOnboardBody() {
  const t = ONBOARD_CONTENT[_onboardLang];
  let html = `<div class="onboard-welcome">${t.welcome}</div>
    <div class="onboard-purpose">${t.purpose}</div>`;
  t.sections.forEach(sec => {
    html += `<div class="onboard-section"><h3>${sec.title}</h3>`;
    sec.steps.forEach((step, i) => {
      html += `<div class="onboard-step">
        <span class="onboard-step-num">${i+1}</span>
        <span>${layoutWords(step, _onboardLang)}</span></div>`;
    });
    html += `</div>`;
  });
  html += `<div class="onboard-note">${t.noteAi}</div>`;
  html += `<div class="onboard-note">${t.note}</div>`;
  if (t.note2) html += `<div class="onboard-note onboard-note-warn">${t.note2}</div>`;
  document.getElementById('onboardBody').innerHTML = html;
  document.getElementById('onboardCloseBtn').textContent = t.closeBtn;
  document.getElementById('onboardDismissLabel').textContent = t.dismiss;
}

function setOnboardLang(lang) {
  _onboardLang = lang;
  document.getElementById('langEn').classList.toggle('active', lang === 'en');
  document.getElementById('langIt').classList.toggle('active', lang === 'it');
  renderOnboardBody();
}

function openOnboarding() {
  setOnboardLang('en');
  openOverlay('onboardOverlay');
}

function closeOnboarding() {
  if (document.getElementById('onboardDismissChk').checked) {
    fetch('/onboarding/dismiss', {method: 'POST'});
  }
  closeOverlay('onboardOverlay');
}

const _onboardingShowing = MS.showOnboarding;
if (_onboardingShowing) window.addEventListener('load', () => { openOnboarding(); });

// ── Auto-update ──
// The app lives on in the menu bar, so its start can be weeks ago.
let _updateOffered = null;     // the version the open popup offers
let _lastUpdateCheck = 0;

// 'offer', 'latest', 'unreachable', or null: unasked, it speaks only to offer an update.
function updateVerdict(data, manual) {
  if (!data || !data.ok) return manual ? 'unreachable' : null;
  if (!data.update_available) return manual ? 'latest' : null;
  return (manual || !data.deferred) ? 'offer' : null;
}

function checkForUpdate(manual) {
  _lastUpdateCheck = Date.now();
  return fetch('/update/check')
    .then(r => r.json())
    .catch(() => null)
    .then(data => {
      const verdict = updateVerdict(data, manual);
      if (verdict === 'offer') showUpdateOffer(data);
      else if (!manual) checkMove(false);
      else if (verdict === 'latest') showToast(`MedSearch ${data.local} is the latest version.`, 'green');
      else if (verdict === 'unreachable') fail("MedSearch couldn't reach GitHub, where its updates are published. "
                                               + 'Check the internet connection and try again.', "Couldn't check for updates");
    });
}

// Never over another dialog or the PDF viewer.
function autoCheckForUpdate() {
  if (MS.onIOS) return;        // the App Store (or Xcode) updates the iOS app
  if (document.readyState !== 'complete') return;
  if (Date.now() - _lastUpdateCheck < 60000) return;
  if (document.querySelector('.modal-overlay.open, .pdf-overlay.open')) return;
  checkForUpdate(false);
}

function checkForUpdatesNow() {
  const btn = document.getElementById('updateCheckBtn');
  btn.disabled = true;
  btn.textContent = 'Checking…';
  checkForUpdate(true).finally(() => {
    btn.disabled = false;
    btn.textContent = 'Check for updates';
  });
}

// Set up afresh each time: a failed update leaves its own title and buttons.
function showUpdateOffer(data) {
  const text = document.getElementById('updateText');
  const actions = document.getElementById('updateActions');
  document.getElementById('updateTitle').textContent = 'Update available';
  document.getElementById('updateProgress').style.display = 'none';
  actions.style.display = 'flex';
  const notes = (data.changes || []).length
    ? `<ul class="update-changes">${data.changes.map(c => `<li>${escHtml(c)}</li>`).join('')}</ul>`
    : '';
  actions.innerHTML = '<button class="btn-secondary" onclick="closeUpdate()">Later</button>'
    + (data.can_apply ? '<button class="btn-primary" id="updateNowBtn" onclick="applyUpdate()">Update now</button>' : '');
  if (data.can_apply) {
    text.innerHTML = `A new version of MedSearch is available.<br><br>
      <span class="ver">${escHtml(data.local)}</span> → <span class="ver">${escHtml(data.remote)}</span>
      ${notes}`;
  } else {
    // Run from source: it can't replace itself.
    text.innerHTML = `A new version (<span class="ver">${escHtml(data.remote)}</span>) is available, but this copy can't update itself.${notes}<br><br>
      Download it from <span class="mono">github.com/H4lBarAd11/MedSearch</span>.`;
  }
  _updateOffered = data.remote;
  openOverlay('updateOverlay');
}

function closeUpdate() {
  if (_moveOffered) {
    fetch('/move/later', {method: 'POST'}).catch(() => {});
    _moveOffered = false;
  }
  if (_updateOffered) {
    fetch('/update/later', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({version: _updateOffered})
    }).catch(() => {});
    _updateOffered = null;
  }
  closeOverlay('updateOverlay');
}

// A failed update keeps the offer, so closing its message puts it off for the day.
function applyUpdate() {
  const offered = _updateOffered;
  _updateOffered = null;
  document.getElementById('updateActions').style.display = 'none';
  document.getElementById('updateProgress').style.display = 'flex';
  document.getElementById('updateProgressText').textContent = 'Downloading update…';

  fetch('/update/apply', {method: 'POST'})
    .then(r => r.json())
    .then(data => {
      const prog = document.getElementById('updateProgress');
      const title = document.getElementById('updateTitle');
      const text = document.getElementById('updateText');
      if (data.ok && data.restarting) {
        document.getElementById('updateProgressText').textContent =
          'MedSearch will close and reopen by itself.';
        return;
      }
      if (data.ok) {
        prog.style.display = 'none';
        title.textContent = 'Already up to date';
        text.innerHTML = escHtml(data.message || `You're on the latest version.`);
        document.getElementById('updateActions').style.display = 'flex';
        document.getElementById('updateActions').innerHTML =
          '<button class="btn-primary" onclick="closeUpdate()">Got it</button>';
      } else {
        prog.style.display = 'none';
        _updateOffered = offered;
        title.textContent = 'Update failed';
        text.innerHTML = escHtml(data.message || 'Could not update.') +
          (data.error ? `<br><br><span style="font-size:0.72rem;color:var(--text3);font-family:var(--mono)">${escHtml(data.error)}</span>` : '');
        document.getElementById('updateActions').style.display = 'flex';
        document.getElementById('updateActions').innerHTML =
          '<button class="btn-secondary" onclick="closeUpdate()">Close</button>';
      }
    })
    .catch(e => {
      _updateOffered = offered;
      document.getElementById('updateProgress').style.display = 'none';
      document.getElementById('updateTitle').textContent = 'Update failed';
      document.getElementById('updateText').textContent = 'Could not reach the update service: ' + e.message;
      document.getElementById('updateActions').style.display = 'flex';
    });
}

// ── The native app, on macOS 26 with Apple silicon ──
// Later, or closing the offer, puts it off for the day; Settings offers it at any time.
let _moveOffered = false;

function checkMove(manual) {
  return fetch('/move/check')
    .then(r => r.json())
    .catch(() => null)
    .then(data => {
      const btn = document.getElementById('moveBtn');
      if (btn) btn.hidden = !(data && data.offer);
      if (data && data.offer && (manual || !data.deferred)) showMoveOffer(data);
    });
}

function showMoveOffer(data) {
  document.getElementById('updateTitle').textContent = 'A new MedSearch for this Mac';
  document.getElementById('updateProgress').style.display = 'none';
  document.getElementById('updateText').innerHTML =
    `MedSearch ${escHtml(data.version)} also comes as an app made for macOS 26: the same searches, sources and AI, `
    + `drawn by macOS itself.<br><br>Moving keeps your settings, history, saved searches, API keys and remembered `
    + `library sign-ins; macOS may ask once to let the new app read the sign-ins. Exports saved in MedSearch go to `
    + `a “MedSearch exports” folder in Downloads.<br><br>MedSearch closes and opens the new app.`;
  const actions = document.getElementById('updateActions');
  actions.style.display = 'flex';
  actions.innerHTML = '<button class="btn-secondary" onclick="closeUpdate()">Later</button>'
    + '<button class="btn-primary" onclick="applyMove()">Move to the new MedSearch</button>';
  _moveOffered = true;
  openOverlay('updateOverlay');
}

function applyMove() {
  _moveOffered = false;
  document.getElementById('updateActions').style.display = 'none';
  document.getElementById('updateProgress').style.display = 'flex';
  document.getElementById('updateProgressText').textContent = 'Downloading the new MedSearch…';
  const failed = message => {
    _moveOffered = true;
    document.getElementById('updateProgress').style.display = 'none';
    document.getElementById('updateTitle').textContent = "Couldn't move to the new MedSearch";
    document.getElementById('updateText').textContent = message;
    const actions = document.getElementById('updateActions');
    actions.style.display = 'flex';
    actions.innerHTML = '<button class="btn-secondary" onclick="closeUpdate()">Close</button>';
  };
  fetch('/move/apply', {method: 'POST'})
    .then(r => r.json())
    .then(data => {
      if (data.ok) document.getElementById('updateProgressText').textContent = 'MedSearch will close and open the new app.';
      else failed(data.message || 'MedSearch could not move.');
    })
    .catch(e => failed('MedSearch did not answer: ' + e.message));
}

window.addEventListener('load', () => {
  if (_onboardingShowing) {
    const iv = setInterval(() => {
      if (!document.getElementById('onboardOverlay').classList.contains('open')) {
        clearInterval(iv);
        setTimeout(autoCheckForUpdate, 800);
      }
    }, 1000);
  } else {
    autoCheckForUpdate();
  }
});
window.addEventListener('focus', autoCheckForUpdate);
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') autoCheckForUpdate();
});

function placeFilterChips() {
  if (!document.documentElement.classList.contains('native-chrome')) return;
  const host = document.getElementById('nativeFilterHost');
  if (!host) return;
  ['peopleChips', 'languageChip'].forEach(id => {
    const el = document.getElementById(id);
    if (el && el.parentElement !== host) host.appendChild(el);
  });
  host.hidden = false;
  if (window.ResizeObserver) new ResizeObserver(() => {
    document.documentElement.style.setProperty('--filter-chips-h', host.offsetHeight + 'px');
  }).observe(host);
}
window.addEventListener('load', () => { placeFilterChips(); const hint = document.querySelector('#emptyState .empty-sub'); if (hint) hint.textContent = emptyHint(); applyAIState(); renderProxyPicker(); loadGuidelineBodies(); maybeAutoSearch(); startPendingSearchPolling(); });

function maybeAutoSearch() {
  const q = MS.autoQuery;
  const src = MS.autoSource;
  if (!q) return;
  runSearchWithSource(q, src, 150);
}

// Also called by the menu bar's quick search (statusbar.py, via evaluate_js).
function runSearchWithSource(q, src, delay) {
  if (!q) return;
  const input = document.getElementById('searchInput');
  if (input) input.value = q;
  if (src) {
    // One source without its key is refused out loud; "all" skips keyless ones quietly.
    const only = document.querySelector(`.db-item[data-db="${src}"]`);
    if (src !== 'all' && only && only.dataset.needsKey && !dbKeyPresent[only.dataset.needsKey]) {
      showApiKeyPrompt(only.dataset.needsKey);
      return;
    }
    document.querySelectorAll('.db-item').forEach(item => {
      const db = item.dataset.db;
      const shouldCheck = (src === 'all') ? true : (db === src);
      const needsKey = item.dataset.needsKey;
      const blocked = shouldCheck && needsKey && !dbKeyPresent[needsKey];
      item.classList.toggle('checked', shouldCheck && !blocked);
    });
    if (!document.querySelectorAll('.db-item.checked').length) {
      const pm = document.querySelector('.db-item[data-db="pubmed"]');
      if (pm) pm.classList.add('checked');
    }
  }
  setTimeout(() => { runSearch(); }, delay || 0);
}

function startPendingSearchPolling() {
  setInterval(async () => {
    try {
      const res = await fetch('/pending_search');
      const data = await res.json();
      if (data && data.pending && data.query) {
        try { window.focus(); } catch(e) {}
        runSearchWithSource(data.query, data.source, 50);
      }
    } catch(e) { }
  }, 1000);
}

// ── National guideline bodies ──
let guidelineBodies = [];
async function loadGuidelineBodies() {
  const sel = document.getElementById('guidelineCountry');
  if (!sel) return;
  try {
    const data = await (await fetch('/guidelines/bodies')).json();
    guidelineBodies = data.bodies || [];
    sel.innerHTML = guidelineBodies.map(b =>
      `<option value="${b.code}" ${b.code === data.selected ? 'selected' : ''}>${escHtml(b.country)} — ${escHtml(shortBodyName(b.name))}</option>`
    ).join('');
    updateGuidelineHint();
  } catch(e) { }
  sel.onchange = () => {
    updateGuidelineHint();
    fetch('/guidelines/country', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                  body: JSON.stringify({country: sel.value})}).catch(() => {});
  };
}

function shortBodyName(name) {
  const m = name.split('—')[0].trim();
  return m || name;
}

function updateGuidelineHint() {
  const sel = document.getElementById('guidelineCountry');
  const hint = document.getElementById('natlGuidelineHint');
  if (!sel || !hint) return;
  const b = guidelineBodies.find(x => x.code === sel.value);
  if (!b) { hint.textContent = ''; return; }
  hint.textContent = b.prefill
    ? `Opens ${b.name} with your search term filled in.`
    : `Opens ${b.name} (type your term there — its site doesn't accept linked searches).`;
}

async function openNationalGuidelines() {
  const sel = document.getElementById('guidelineCountry');
  if (!sel || !sel.value) return;
  const query = (document.getElementById('searchInput')?.value || '').trim();
  try {
    const res = await fetch('/guidelines/link', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({country: sel.value, query})
    });
    const data = await res.json();
    if (data.ok && data.url) {
      openInAppBrowser(data.url, data.name);
    } else {
      fail(data.message || 'Could not open guidelines.');
    }
  } catch(e) {
    fail('Could not open guidelines: ' + e.message);
  }
}

let synthesisOpen  = false;
let searchRunning  = false;
let lastSearchParams = null;
let sortMode = 'relevance';

// URLs are the user's to fill in. openurl: the library's own catalogue (see libraryOpenUrl).
const PREDEFINED_INSTITUTIONS = [
  {id: 'unitn', label: 'UniTN', url: 'https://ezp.biblio.unitn.it', predefined: true,
   openurl: 'https://strutture-provincia.primo.exlibrisgroup.com/discovery/openurl?institution=39SBT_INST&vid=39SBT_INST:39SBT_UNI_TN'},
  {id: 'asuit', label: 'ASUIT', url: '', predefined: true, openurl: ''},
  {id: 'fbk',   label: 'FBK',   url: '', predefined: true, openurl: ''},
];

let savedProxies = MS.institutionProxies;
let activeProxy = MS.activeProxy;

function buildInstitutions() {
  const byId = {};
  (savedProxies || []).forEach(p => { if (p.id) byId[p.id] = p; });
  const merged = PREDEFINED_INSTITUTIONS.map(base => {
    const saved = byId[base.id];
    return {
      id: base.id,
      label: base.label,
      url: saved && saved.url != null ? saved.url : base.url,
      // Saved only when changed, so a corrected built-in address reaches everyone.
      openurl: saved && saved.openurl != null ? saved.openurl : base.openurl,
      predefined: true,
      remember: !!(saved && saved.remember_signin === true),
    };
  });
  (savedProxies || []).forEach(p => {
    if (!p.id) merged.push({id: null, label: p.label || 'Institution', url: p.url || '',
                            openurl: p.openurl || '',
                            predefined: false, remember: p.remember_signin === true});
  });
  return merged;
}

// Display only: signins.domain_of applies the same rule and decides.
function signinDomain(url) {
  const shared = new Set(['ac', 'co', 'com', 'edu', 'gov', 'net', 'nhs', 'org']);
  let s = String(url || '').trim().toLowerCase();
  if (s.includes('://')) s = s.slice(s.indexOf('://') + 3);
  let host = s.split('/')[0].split('?')[0].split('#')[0];
  host = host.split('@').pop().split(':')[0].replace(/^\.+|\.+$/g, '');
  const labels = host.split('.').filter(Boolean);
  if (labels.length < 2 || labels.every(x => /^\d+$/.test(x))) return host;
  const second = labels[labels.length - 2];
  const keep = labels.length >= 3 && (second.length <= 2 || shared.has(second)) ? 3 : 2;
  return labels.slice(-keep).join('.');
}

let institutionProxies = buildInstitutions();

function activeLibrary() {
  if (activeProxy === -1) return null;
  return institutionProxies[activeProxy] || null;
}

function currentProxyUrl() {
  if (activeProxy === -1) return '';
  const p = institutionProxies[activeProxy];
  return p && p.url ? p.url.trim() : '';
}

// A native window has the user's sign-in and no X-Frame-Options limits, unlike an iframe.
function openInAppBrowser(url, title) {
  if (!url) return;
  closePdf();
  try {
    if (window.pywebview && window.pywebview.api && window.pywebview.api.open_external) {
      window.pywebview.api.open_external(url, title || 'MedSearch — Article');
      return;
    }
  } catch (e) { }
  window.open(url, '_blank', 'noopener');
}

// ── Author and institution ──
// Picked: {name, hint, openalex, orcid}; typed: {name} alone, searched as written.
const people = {author: null, institution: null};
const PEOPLE_LABEL = {author: 'Author', institution: 'Institution'};
const _suggested = {author: [], institution: []};
const _activeOption = {author: -1, institution: -1};
// Per field, so typing in one never cancels the other's suggestions.
const _suggestTimer = {author: null, institution: null};
const _suggestAsked = {author: 0, institution: 0};

function setPerson(kind, value) {
  people[kind] = value && value.name ? value : null;
  const input = document.getElementById(kind + 'Input');
  if (input) input.value = people[kind] ? people[kind].name : '';
  renderPeopleChips();
}

function clearPeople(kind) {
  setPerson(kind, null);
  hideSuggestions(kind);
}

function personLine(kind, p) {
  return `${PEOPLE_LABEL[kind]}: ${p.name}` + (p.openalex ? (p.hint ? ` (${p.hint})` : '') : ' (as typed)');
}

function renderPeopleChips() {
  const box = document.getElementById('peopleChips');
  if (!box) return;
  box.innerHTML = ['author', 'institution'].filter(k => people[k]).map(k => `
    <span class="sources-chip people-chip" title="${escHtml(personLine(k, people[k]))}">
      <button type="button" class="people-chip-name" onclick="openOptionsPanel()"><span>${PEOPLE_LABEL[k]}: ${escHtml(people[k].name)}</span></button>
      <button type="button" class="people-chip-x" onclick="clearPeople('${k}')" aria-label="Stop narrowing the search to this ${k}">${ico('close')}</button>
    </span>`).join('');
}

// ── Languages ──
// Two-letter codes, English first; none means any.
let languages = MS.languages || [];
const LANGUAGE_NAMES = Object.fromEntries(MS.languageNames || []);

function languagesAfterAdding(list, code) {
  if (!code || list.includes(code)) return list;
  const out = list.length ? [...list, code] : ['en', code];
  return [...out.filter(c => c === 'en'), ...out.filter(c => c !== 'en')].filter((c, i, a) => a.indexOf(c) === i);
}

function languageLabel(list) {
  return list.map(c => LANGUAGE_NAMES[c] || c).join(', ');
}

function setLanguages(list) {
  languages = list;
  renderLanguages();
  fetch('/languages', {method: 'POST', headers: {'Content-Type': 'application/json'},
                       body: JSON.stringify({languages})}).catch(() => {});
}

function addLanguage(code) { setLanguages(languagesAfterAdding(languages, code)); }
function removeLanguage(code) { setLanguages(languages.filter(c => c !== code)); }

function renderLanguages() {
  const list = document.getElementById('languageList');
  const add = document.getElementById('languageAdd');
  const chip = document.getElementById('languageChip');
  if (list) list.innerHTML = languages.length ? languages.map(c => `
    <span class="sources-chip people-chip"><span class="people-chip-name"><span>${escHtml(LANGUAGE_NAMES[c] || c)}</span></span>
      <button type="button" class="people-chip-x" onclick="removeLanguage('${escAttr(c)}')" aria-label="Stop searching in ${escHtml(LANGUAGE_NAMES[c] || c)}">${ico('close')}</button>
    </span>`).join('') : '<span class="language-any">Any</span>';
  if (add) add.innerHTML = '<option value="">Add a language…</option>' +
    Object.keys(LANGUAGE_NAMES).filter(c => !languages.includes(c))
      .map(c => `<option value="${escHtml(c)}">${escHtml(LANGUAGE_NAMES[c])}</option>`).join('');
  if (chip) chip.innerHTML = !languages.length ? '' : `
    <span class="sources-chip people-chip" title="Searching in ${escHtml(languageLabel(languages))} only">
      <button type="button" class="people-chip-name" onclick="openOptionsPanel()"><span>${escHtml(languageLabel(languages))}</span></button>
      <button type="button" class="people-chip-x" onclick="setLanguages([])" aria-label="Search in any language">${ico('close')}</button>
    </span>`;
}

function openOptionsPanel() {
  const panel = document.getElementById('panelOptions');
  if (panel.hidden) togglePanel('panelOptions', document.getElementById('dockOptions'));
}

function suggestionHint(it) {
  const works = Number(it.works || 0);
  return [it.hint, `${works.toLocaleString('en')} paper${works === 1 ? '' : 's'}`, it.orcid ? 'ORCID' : '']
    .filter(Boolean).join(' · ');
}

function showSuggestions(kind, data) {
  const list = document.getElementById(kind + 'List');
  const input = document.getElementById(kind + 'Input');
  _suggested[kind] = data.ok ? (data.items || []) : [];
  _activeOption[kind] = -1;
  if (!data.ok) {
    list.innerHTML = `<div class="people-note">${escHtml(data.message || "OpenAlex didn't answer.")} ` +
                     `What you typed will be searched as written.</div>`;
  } else if (!_suggested[kind].length) {
    list.innerHTML = `<div class="people-note">OpenAlex suggests nothing for this. ` +
                     `It will be searched as written.</div>`;
  } else {
    list.innerHTML = _suggested[kind].map((it, i) => `
      <div class="people-option" role="option" id="${kind}Opt${i}" aria-selected="false"
           onmousedown="event.preventDefault(); pickSuggestion('${kind}', ${i})">
        <div class="people-option-name">${escHtml(it.name)}</div>
        <div class="people-option-hint">${escHtml(suggestionHint(it))}</div>
      </div>`).join('');
  }
  list.hidden = false;
  input.setAttribute('aria-expanded', 'true');
}

function hideSuggestions(kind) {
  const list = document.getElementById(kind + 'List');
  const input = document.getElementById(kind + 'Input');
  if (list) list.hidden = true;
  if (input) { input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); }
}

function pickSuggestion(kind, i) {
  const it = _suggested[kind][i];
  if (!it) return;
  setPerson(kind, {name: it.name, hint: it.hint || '', openalex: it.openalex, orcid: it.orcid || null});
  hideSuggestions(kind);
}

async function askSuggestions(kind, text) {
  const asked = ++_suggestAsked[kind];
  let data;
  try {
    data = await (await fetch(`/people/suggest?kind=${kind}&q=${encodeURIComponent(text)}`)).json();
  } catch (e) {
    data = {ok: false, message: 'MedSearch did not answer.'};
  }
  // Only the answer to the latest keystroke is shown.
  if (asked !== _suggestAsked[kind] || document.getElementById(kind + 'Input').value.trim() !== text) return;
  showSuggestions(kind, data);
}

document.querySelectorAll('.people-input').forEach(input => {
  const kind = input.dataset.kind;
  input.addEventListener('input', () => {
    const text = input.value.trim();
    people[kind] = text ? {name: text} : null;
    renderPeopleChips();
    clearTimeout(_suggestTimer[kind]);
    if (text.length < 2) { hideSuggestions(kind); return; }
    _suggestTimer[kind] = setTimeout(() => askSuggestions(kind, text), 250);
  });
  input.addEventListener('keydown', e => {
    const list = document.getElementById(kind + 'List');
    const open = !list.hidden && _suggested[kind].length;
    if (e.key === 'Escape' && !list.hidden) {
      e.preventDefault(); e.stopPropagation(); hideSuggestions(kind); return;
    }
    if (!open) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const n = _suggested[kind].length, cur = _activeOption[kind];
      _activeOption[kind] = e.key === 'ArrowDown' ? (cur + 1) % n : (cur <= 0 ? n - 1 : cur - 1);
      list.querySelectorAll('.people-option').forEach((o, i) => {
        o.classList.toggle('active', i === _activeOption[kind]);
        o.setAttribute('aria-selected', i === _activeOption[kind] ? 'true' : 'false');
      });
      input.setAttribute('aria-activedescendant', `${kind}Opt${_activeOption[kind]}`);
    } else if (e.key === 'Enter' && _activeOption[kind] >= 0) {
      e.preventDefault();
      pickSuggestion(kind, _activeOption[kind]);
    }
  });
  input.addEventListener('blur', () => setTimeout(() => hideSuggestions(kind), 150));
});

function peopleForSearch() {
  return {author: people.author ? {...people.author} : null,
          institution: people.institution ? {...people.institution} : null};
}

function describeSearch(params) {
  const said = ['author', 'institution'].filter(k => params[k]).map(k => `${k}: ${params[k].name}`);
  if (!said.length) return params.query || '';
  return params.query ? `${params.query} (${said.join('; ')})` : said.join('; ');
}

// Scholar has no API, so its page is opened. Its author: operator wants "J Doe".
function scholarAuthor(name) {
  const particles = new Set(['van', 'von', 'der', 'den', 'de', 'del', 'della', 'dei', 'degli',
    'di', 'da', 'dos', 'das', 'do', 'du', 'le', 'la', 'ter', 'ten', 'bin', 'al', 'el']);
  name = String(name || '').replace(/"/g, ' ').replace(/\s+/g, ' ').trim();
  let family, given;
  if (name.includes(',')) {
    [family, given] = [name.slice(0, name.indexOf(',')).trim(), name.slice(name.indexOf(',') + 1).trim()];
  } else {
    const words = name.split(' ');
    let i = words.length - 1;
    while (i > 0 && particles.has(words[i - 1].toLowerCase())) i--;
    family = words.slice(i).join(' ');
    given = words.slice(0, i).join(' ');
    if (words.length > 1 && /^(?:[A-Z]\.?){1,3}$/.test(words[words.length - 1])) {
      family = words.slice(0, -1).join(' ');
      given = words[words.length - 1];
    }
  }
  const initial = (given.match(/\p{L}/u) || [''])[0].toUpperCase();
  return initial ? `${initial} ${family}` : family;
}
function scholarUrl(query, yearFrom, yearTo, author) {
  const words = [query, author ? `author:"${scholarAuthor(author)}"` : ''].filter(Boolean).join(' ');
  const p = new URLSearchParams({q: words});
  if (/^\d{4}$/.test(String(yearFrom || '').trim())) p.set('as_ylo', String(yearFrom).trim());
  if (/^\d{4}$/.test(String(yearTo || '').trim()))   p.set('as_yhi', String(yearTo).trim());
  return 'https://scholar.google.com/scholar?' + p.toString();
}

function openGoogleScholar() {
  const q = (document.getElementById('searchInput').value || '').trim();
  const author = people.author ? people.author.name : '';
  if (!q && !author) {
    fail('Type what to look for in the search box, or set an author under Options, ' +
         'then open Google Scholar.', 'Nothing to search for');
    return;
  }
  closePanels(true);
  if (people.institution)
    showToast("Google Scholar can't be narrowed to an institution: it opens without it.", '');
  openInAppBrowser(scholarUrl(q, document.getElementById('yearFrom').value,
                              document.getElementById('yearTo').value, author), 'Google Scholar');
}

// ── Library resources ──
// Search addresses with {q} for the words, opened through the active library.
let libraryResources = MS.libraryResources || {on: [], own: []};
let resourceDraft = null;

function activeResources(saved, presets) {
  return [...presets.filter(p => (saved.on || []).includes(p.id)), ...(saved.own || [])];
}

function resourceUrl(template, query) {
  return template.split('{q}').join(encodeURIComponent(query));
}

function resourceProblem(name, url) {
  if (!name) return 'A library resource has no name.';
  if (!/^https?:\/\/[^\s/]+\.\S+$/.test(url) || url.length > 1000)
    return `${name}: the search address must be a web address, beginning https://, with no spaces.`;
  if (!url.includes('{q}'))
    return `${name}: the search address needs {q} where the words go. Search the site for one word, ` +
           'copy the address, and put {q} in place of the word.';
  return '';
}

// Must match the form index.html draws at start.
function renderResourceButtons() {
  const wrap = document.getElementById('resourceButtons');
  if (!wrap) return;
  wrap.innerHTML = activeResources(libraryResources, MS.resourcePresets || []).map((r, i) =>
    `<button class="select-all-btn scholar-btn" type="button" onclick="openLibraryResource(${i})">` +
    `${ico('external')} Search ${escHtml(r.name)}</button>`).join('');
}

function openLibraryResource(i) {
  const r = activeResources(libraryResources, MS.resourcePresets || [])[i];
  if (!r) return;
  const q = (document.getElementById('searchInput').value || '').trim();
  if (!q) {
    fail(`Type what to look for in the search box, then open ${r.name}.`, 'Nothing to search for');
    return;
  }
  closePanels(true);
  if (people.author || people.institution)
    showToast(`${r.name} can't be narrowed to an author or an institution: it opens with the words only.`, '');
  openInAppBrowser(proxify(resourceUrl(r.url, q)), r.name);
}

function renderResourceList() {
  const wrap = document.getElementById('resourceList');
  if (!wrap || !resourceDraft) return;
  const presets = (MS.resourcePresets || []).map(p => `
    <div class="proxy-row">
      <input type="checkbox" class="proxy-active" ${resourceDraft.on.includes(p.id) ? 'checked' : ''}
             onchange="toggleResource('${escAttr(p.id)}', this.checked)" title="Show Search ${escHtml(p.name)}">
      <span class="proxy-name">${escHtml(p.name)}</span>
    </div>`);
  const own = resourceDraft.own.map((r, i) => `
    <div class="proxy-row">
      <input type="checkbox" class="proxy-active" checked disabled title="Added by you">
      <span class="proxy-name">${escHtml(r.name)}</span>
      <button class="proxy-del" type="button" onclick="removeOwnResource(${i})" title="Remove">${ico('close')}</button>
      <div class="resource-address">${escHtml(r.url)}</div>
    </div>`);
  wrap.innerHTML = [...presets, ...own].join('');
}

function toggleResource(id, on) {
  resourceDraft.on = resourceDraft.on.filter(x => x !== id).concat(on ? [id] : []);
}

function addOwnResource() {
  const nameEl = document.getElementById('resourceName'), urlEl = document.getElementById('resourceUrl');
  const name = nameEl.value.split(/\s+/).filter(Boolean).join(' '), url = urlEl.value.trim();
  if (!name && !url) return true;
  const problem = resourceProblem(name, url);
  if (problem) { fail(problem, "Couldn't add the library resource"); return false; }
  resourceDraft.own.push({name, url});
  nameEl.value = urlEl.value = '';
  renderResourceList();
  return true;
}

function removeOwnResource(i) {
  resourceDraft.own.splice(i, 1);
  renderResourceList();
}

// Through the active library's proxy: EZProxy (both modes) or OpenAthens.
function proxify(url) {
  const p = currentProxyUrl();
  if (!p || !url) return url;

  // ── Mode 1: prefix style (contains/ends with "url=") ──
  if (/url=$/i.test(p) || p.endsWith('=') || /\?url=/i.test(p)) {
    return (/\?url=/i.test(p) ? p : p) + encodeURIComponent(url);
  }

  let proxyDomain = p.replace(/^https?:\/\//i, '').replace(/\/.*$/, '');

  // ── Mode 2: hostname-rewriting (e.g. *.ezp.biblio.unitn.it) ──
  if (proxyDomain && !/\//.test(p.replace(/^https?:\/\//i, '')) && !p.includes('?')) {
    try {
      const u = new URL(url);
      const rewrittenHost = u.hostname.replace(/-/g, '--').replace(/\./g, '-')
                            + '.' + proxyDomain;
      return `${u.protocol}//${rewrittenHost}${u.pathname}${u.search}${u.hash}`;
    } catch (e) { return url; }
  }

  // ── Fallback: append after the proxy host ──
  return p.replace(/\/$/, '') + '/' + url.replace(/^https?:\/\//, '');
}

// ── Appearance and sort order ──
// The server keeps the choice and has the native windows follow it.
let appearance = MS.appearance || 'system';
function renderAppearance() {
  document.querySelectorAll('#appearanceToggle .sort-opt').forEach(b => {
    const on = b.dataset.appearance === appearance;
    b.classList.toggle('active', on);
    b.setAttribute('aria-checked', on ? 'true' : 'false');
    b.setAttribute('role', 'radio');
  });
}
function setAppearance(value) {
  if (!['system', 'light', 'dark'].includes(value)) return;
  appearance = value;
  if (window.__msAppearance) window.__msAppearance(value);
  renderAppearance();
  fetch('/appearance', {method: 'POST', headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({appearance: value})}).catch(() => {});
}
renderAppearance();

function setSortMode(mode, suppressRerun) {
  if (mode !== 'relevance' && mode !== 'date') mode = 'relevance';
  sortMode = mode;
  document.querySelectorAll('#sortToggle .sort-opt').forEach(b => {
    b.classList.toggle('active', b.dataset.sort === mode);
  });
  if (!suppressRerun && allArticles.filter(Boolean).length && !searchRunning) {
    runSearch();
  }
}

// ── Databases ──
// Which keyed databases have a key
let dbKeyPresent = {
  scopus:          MS.hasScopus,
  wos:             MS.hasWos,
  ieee:            MS.hasIeee,
  semanticscholar: MS.hasSemanticscholar,
  googlebooks:     MS.hasGooglebooks,
};

document.querySelectorAll('.db-item').forEach(item => {
  item.addEventListener('click', () => {
    const needsKey = item.dataset.needsKey;
    const turningOn = !item.classList.contains('checked');
    if (turningOn && needsKey && !dbKeyPresent[needsKey]) {
      showApiKeyPrompt(needsKey);
      return;
    }
    item.classList.toggle('checked');
    rememberSources();
  });
});

document.getElementById('selectAllBtn').addEventListener('click', () => {
  const items = document.querySelectorAll('.db-item');
  const allOn = [...items].every(i => i.classList.contains('checked'));
  items.forEach(i => {
    if (!allOn && i.dataset.needsKey && !dbKeyPresent[i.dataset.needsKey]) return;
    i.classList.toggle('checked', !allOn);
  });
  document.getElementById('selectAllBtn').textContent = allOn ? 'Select all' : 'Deselect all';
  rememberSources();
});

document.getElementById('selectAllBtn').textContent =
  [...document.querySelectorAll('.db-item')].every(i => i.classList.contains('checked'))
    ? 'Deselect all' : 'Select all';

// Called by the panel's two clicks only: other searches change the ticks for that search alone.
function rememberSources() {
  fetch('/sources', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({sources: getSelectedDBs()})
  }).catch(() => {});
}

function getSelectedDBs() {
  return [...document.querySelectorAll('.db-item.checked')].map(i => i.dataset.db);
}

const _DB_SHORT = {pubmed: 'PubMed', cochrane: 'Cochrane', guidelines: 'Guidelines',
                   clinicaltrials: 'ClinicalTrials.gov', arxiv: 'arXiv', scopus: 'Scopus',
                   wos: 'Web of Science', europepmc: 'Europe PMC', openalex: 'OpenAlex',
                   crossref: 'Crossref', core: 'CORE', ieee: 'IEEE Xplore',
                   semanticscholar: 'Semantic Scholar', bookshelf: 'NCBI Bookshelf',
                   openlibrary: 'Open Library', googlebooks: 'Google Books'};
function updateSourcesSummary() {
  const dbs = getSelectedDBs();
  const label = document.getElementById('dockSourcesLabel');
  const chip  = document.getElementById('dockSources');
  if (!label) return;
  label.textContent = !dbs.length ? 'No source'
                    : _DB_SHORT[dbs[0]] + (dbs.length > 1 ? ` + ${dbs.length - 1}` : '');
  chip.classList.toggle('empty', !dbs.length);
  chip.title = dbs.length ? 'Searching: ' + dbs.map(d => _DB_SHORT[d]).join(', ') + ' — click to change'
                          : 'Choose at least one database';
}
new MutationObserver(updateSourcesSummary)
  .observe(document.getElementById('dbList'), {subtree: true, attributes: true, attributeFilter: ['class']});
updateSourcesSummary();
renderLanguages();

// ── API key prompt ──
const DB_KEY_INFO = {
  scopus: {
    name: 'Scopus',
    intro: 'Scopus is a premium database from Elsevier. To search it, you need a free API key:',
    steps: [
      'Go to <a href="https://dev.elsevier.com" target="_blank">dev.elsevier.com</a> and sign in (institutional access often required).',
      'Create an API key under "My API Keys".',
      'Paste it into <strong>Settings</strong> (bottom bar) → Scopus, and Save.',
    ],
  },
  wos: {
    name: 'Web of Science',
    intro: 'Web of Science is a premium database from Clarivate. To search it, you need an API key:',
    steps: [
      'Go to <a href="https://developer.clarivate.com" target="_blank">developer.clarivate.com</a> and request access to the WoS Starter API.',
      'Once approved, copy your API key.',
      'Paste it into <strong>Settings</strong> (bottom bar) → Web of Science, and Save.',
    ],
  },
  ieee: {
    name: 'IEEE Xplore',
    intro: 'IEEE Xplore is the engineering and computing library of the IEEE. To search it, you need a free API key:',
    steps: [
      'Go to <a href="https://developer.ieee.org" target="_blank">developer.ieee.org</a>, register and request a key for the Metadata Search API.',
      'Once it is active (this can take a while), copy the key.',
      'Paste it into <strong>Settings</strong> (bottom bar) → IEEE Xplore, and Save.',
    ],
  },
  semanticscholar: {
    name: 'Semantic Scholar',
    intro: 'Semantic Scholar refuses most searches made without a key. The key is free:',
    steps: [
      'Fill in the request form at <a href="https://www.semanticscholar.org/product/api" target="_blank">semanticscholar.org/product/api</a>.',
      'Semantic Scholar sends the key by email.',
      'Paste it into <strong>Settings</strong> (bottom bar) → Semantic Scholar, and Save.',
    ],
  },
  googlebooks: {
    name: 'Google Books',
    intro: 'Google Books answers no searches made without a key. The key is free, from a Google account:',
    steps: [
      'In the <a href="https://console.cloud.google.com/apis/library/books.googleapis.com" target="_blank">Google Cloud console</a>, create a project and turn on the Books API.',
      'Under APIs &amp; Services → Credentials, choose Create credentials → API key, and copy the key it shows: one line beginning <code>AIza</code>.',
      'Paste it into <strong>Settings</strong> (bottom bar) → Google Books, and Save.',
    ],
  },
};

function showApiKeyPrompt(dbKey) {
  const info = DB_KEY_INFO[dbKey];
  if (!info) return;
  document.getElementById('apiKeyPromptTitle').textContent = `${info.name} needs an API key`;
  document.getElementById('apiKeyPromptBody').innerHTML =
    `<div>${info.intro}</div><ol>${info.steps.map(s => `<li>${s}</li>`).join('')}</ol>`;
  openOverlay('apiKeyPromptOverlay');
}

function closeApiKeyPrompt() {
  closeOverlay('apiKeyPromptOverlay');
}

function goToSettingsFromPrompt() {
  closeApiKeyPrompt();
  openSettings();
}

const DB_KEY_SETTING = {scopus: 'scopus_api_key', wos: 'wos_api_key', ieee: 'ieee_api_key',
                        semanticscholar: 'semantic_scholar_api_key',
                        googlebooks: 'google_books_api_key'};

// From /settings' masked values: only whether each key is set.
function refreshDbKeyBadges(settings) {
  for (const [k, setting] of Object.entries(DB_KEY_SETTING)) {
    dbKeyPresent[k] = !!(settings && settings[setting]);
    const badge = document.getElementById('badge_' + k);
    if (!badge) continue;
    if (dbKeyPresent[k]) {
      badge.textContent = 'Available';
      badge.classList.remove('needs-key');
      badge.classList.add('available');
    } else {
      badge.textContent = 'API required';
      badge.classList.remove('available');
      badge.classList.add('needs-key');
      const item = document.querySelector(`.db-item[data-db="${k}"]`);
      if (item) item.classList.remove('checked');
    }
  }
}

// Mirrors the backend's is_power_query.
function detectPowerQuery(q) {
  if (/\b(AND|OR|NOT)\b/.test(q)) return true;
  if (/\[[a-zA-Z/ ]+\]/.test(q))  return true;
  if (q.includes('"'))            return true;
  return false;
}
function updateQueryHint() {
  const hint = document.getElementById('queryModeHint');
  if (!hint) return;
  const q = (document.getElementById('searchInput').value || '');
  const strict = document.getElementById('strictToggle').checked;
  if (q.trim() && detectPowerQuery(q)) {
    hint.textContent = 'Advanced query \u2014 operators & tags respected (toggle ignored)';
    hint.classList.add('power');
  } else if (strict) {
    hint.textContent = 'Strict \u2014 words must co-occur in title/abstract';
    hint.classList.remove('power');
  } else {
    hint.textContent = 'Broad \u2014 auto-expanded with synonyms & MeSH';
    hint.classList.remove('power');
  }
}
const _searchInputEl = document.getElementById('searchInput');
if (_searchInputEl) {
  _searchInputEl.addEventListener('input', updateQueryHint);
}
const _strictEl = document.getElementById('strictToggle');
if (_strictEl) {
  _strictEl.addEventListener('change', updateQueryHint);
}

// ── Search (progressive streaming) ──
let searchAbortController = null;
const erroredSources = new Map();   // source → error text
let doiLookup  = 0;
let doiMissing = null;   // {count, text}: the DOIs nothing was found for

function runSearch(isLoadMore) {
  // As an event handler the first argument is a MouseEvent: only an explicit true counts.
  isLoadMore = (isLoadMore === true);
  if (isLoadMore && !lastSearchParams) return;
  const query = isLoadMore ? lastSearchParams.query
                           : document.getElementById('searchInput').value.trim();
  const dbs   = isLoadMore ? lastSearchParams.sources : getSelectedDBs();
  const who   = isLoadMore ? {author: lastSearchParams.author, institution: lastSearchParams.institution}
                           : peopleForSearch();
  if (!query && !who.author && !who.institution) {
    fail('Type what you are looking for in the search box, or set an author or an institution ' +
         'under Options.', 'No search terms');
    return;
  }
  if (!dbs.length) { fail(layoutWords('{Click} the sources button {sourcesWhere} and tick at least one database.'), 'No database selected'); return; }
  if (searchRunning) return;

  searchRunning = true;
  setSearchButtonStop(true);
  if (!isLoadMore) {
    allArticles = [];
    erroredSources.clear();
    doiLookup = 0;
    doiMissing = null;
    closeSynthesis();
    resetAssistantSuggestions();
  }

  searchAbortController = new AbortController();

  const perSource = parseInt(document.getElementById('maxResults').value) || 10;
  lastSearchParams = {
    query,
    sources:     dbs,
    max_results: perSource,
    year_from:   document.getElementById('yearFrom').value || null,
    year_to:     document.getElementById('yearTo').value   || null,
    strict:      document.getElementById('strictToggle').checked,
    sort:        sortMode,
    author:      who.author,
    institution: who.institution,
    languages:   [...languages],
    load_more:   isLoadMore,
  };
  if (isLoadMore) {
    const prev = window._lastFullParams || {};
    Object.assign(lastSearchParams, {year_from: prev.year_from, year_to: prev.year_to,
                                     strict: prev.strict, sort: prev.sort,
                                     author: prev.author, institution: prev.institution,
                                     languages: prev.languages});
  } else {
    window._lastFullParams = Object.assign({}, lastSearchParams);
  }

  // Fresh search: rebuild the results area.
  if (!isLoadMore) {
    scaffoldResults();
    setStatus('searching', 'Searching…');
  } else {
    const oldBtn = document.getElementById('loadMoreWrap');
    if (oldBtn) oldBtn.remove();
    setStatus('searching', 'Finding more…');
  }

  fetch('/search_stream', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify(lastSearchParams),
    signal: searchAbortController.signal
  }).then(response => {
    const reader  = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    function pump() {
      return reader.read().then(({done, value}) => {
        if (done) { finishSearch(query, isLoadMore); return; }
        buffer += decoder.decode(value, {stream:true});

        const parts = buffer.split('\n\n');
        buffer = parts.pop();
        for (const part of parts) {
          const line = part.trim();
          if (!line.startsWith('data:')) continue;
          try { handleSearchEvent(JSON.parse(line.slice(5).trim())); }
          catch(e) { /* keep-alives don't parse */ }
        }
        return pump();
      });
    }
    return pump();
  }).catch(e => {
    if (e.name === 'AbortError') {
      setStatus('done', `Search stopped · ${allArticles.length} result${allArticles.length===1?'':'s'} kept`);
      cleanupAfterSearch();
      return;
    }
    setStatus('error', 'Search failed: ' + e.message);
    fail(e.message, 'The search failed');
    cleanupAfterSearch();
  });
}

function stopSearch() {
  if (searchAbortController) {
    searchAbortController.abort();
    searchAbortController = null;
  }
}

function cleanupAfterSearch() {
  searchRunning = false;
  setSearchButtonStop(false);
  document.querySelectorAll('.source-group').forEach(g => {
    const body = g.querySelector('.source-body');
    const spin = g.querySelector('.source-spinner');
    const cards = body ? body.querySelectorAll('.article-card').length : 0;
    if (spin) {
      if (cards > 0) {
        spin.outerHTML = `<span class="source-count">${cards}</span>`;
      } else {
        g.remove();
      }
    } else if (body && !body.children.length) {
      g.remove();
    }
  });
  const prog = document.getElementById('searchProgress');
  if (prog) prog.textContent = '';
}

function setSearchButtonStop(isStop) {
  const btn = document.getElementById('searchBtn');
  if (!btn) return;
  if (isStop) {
    btn.textContent = 'Stop';
    btn.classList.add('stop-btn');
    btn.disabled = false;
    btn.onclick = () => stopSearch();
  } else {
    btn.textContent = 'Search';
    btn.classList.remove('stop-btn');
    btn.disabled = false;
    // Wrapped: a bare runSearch would get the click event as isLoadMore.
    btn.onclick = () => runSearch();
  }
}

function scaffoldResults() {
  const area = document.getElementById('resultsArea');
  area.innerHTML = `
    <div id="meshSlot"></div>
    <div class="results-header" id="resultsHeader">
      <div class="results-count"><strong id="runningCount">0</strong> <span id="runningNoun">articles</span>
        <span id="searchProgress" class="search-progress"></span>
      </div>
      <div class="action-row">
        <button class="action-btn primary ai-synthesis-btn" onclick="openSynthesis()" style="${aiEnabled ? '' : 'display:none'}">${ico('brain')} AI Synthesis</button>
        <button class="action-btn" onclick="saveCurrentSearch()">${ico('star')} Save</button>
        <button class="action-btn" onclick="openExport()">${ico('download')} Export</button>
      </div>
    </div>
    <div class="result-filters" id="resultFilters" hidden>
      <span class="rf-label">Show</span>
      <label class="rf-check"><input type="checkbox" id="rfOpen" onchange="applyResultFilters()"> Free full text only</label>
      <select class="rf-select" id="rfType" onchange="applyResultFilters()" aria-label="Study type">
        <option value="">All study types</option>
      </select>
      <select class="rf-select" id="rfQuartile" onchange="applyResultFilters()" aria-label="Journal quartile"
              title="Quartiles are known only for a built-in list of major journals; others are hidden by this filter.">
        <option value="">Any journal</option>
        <option value="Q1">Q1 journals</option>
        <option value="Q1Q2">Q1–Q2 journals</option>
      </select>
      <span class="rf-count" id="rfCount"></span>
    </div>
    <div id="sourceGroups"></div>`;
}

// Filters hide cards; they never refetch.
const _TYPE_ORDER = ['Meta-analysis','Systematic review','Guideline','RCT','Clinical trial',
                     'Observational','Review','Case report','Preprint','Registered trial','Book'];
function _refreshTypeOptions() {
  const sel = document.getElementById('rfType');
  if (!sel) return;
  const present = new Set();
  allArticles.forEach(a => (a && a.pub_types || []).forEach(t => present.add(t)));
  const want = _TYPE_ORDER.filter(t => present.has(t));
  const have = [...sel.options].slice(1).map(o => o.value);
  if (want.join('|') === have.join('|')) return;
  const cur = sel.value;
  sel.innerHTML = '<option value="">All study types</option>' +
    want.map(t => `<option value="${escHtml(t)}">${escHtml(t)}</option>`).join('');
  sel.value = want.includes(cur) ? cur : '';
}

function applyResultFilters() {
  const bar = document.getElementById('resultFilters');
  if (!bar) return;
  _refreshTypeOptions();
  const openOnly = document.getElementById('rfOpen').checked;
  const type     = document.getElementById('rfType').value;
  const q        = document.getElementById('rfQuartile').value;
  let shown = 0, total = 0;
  document.querySelectorAll('.article-card').forEach(card => {
    const a = allArticles[parseInt((card.id || '').replace('card_', ''), 10)];
    if (!a) return;
    total++;
    const ok = (!openOnly || a.access_kind === 'open')
            && (!type || (a.pub_types || []).includes(type))
            && (!q || (q === 'Q1' ? a.quartile === 'Q1' : ['Q1','Q2'].includes(a.quartile)));
    card.hidden = !ok;
    if (ok) shown++;
  });
  bar.hidden = total === 0;
  const active = openOnly || type || q;
  document.getElementById('rfCount').textContent = active ? `${shown} of ${total} shown` : '';
}

document.getElementById('resultsScroll').addEventListener('scroll', function () {
  const h = document.getElementById('resultsHeader');
  if (!h) return;
  const stickAt = this.getBoundingClientRect().top + 102;   // css: top -16px + 118px padding
  h.classList.toggle('stuck', h.getBoundingClientRect().top <= stickAt + 1);
}, {passive: true});

function resetToHome() {
  if (typeof stopSearch === 'function') stopSearch();
  if (typeof closeSynthesis === 'function') closeSynthesis();

  allArticles = [];
  lastSearchParams = null;
  resetAssistantSuggestions();

  const q = document.getElementById('searchInput');
  if (q) q.value = '';
  const yf = document.getElementById('yearFrom');  if (yf) yf.value = '';
  const yt = document.getElementById('yearTo');    if (yt) yt.value = '';
  clearPeople('author');
  clearPeople('institution');
  const mr = document.getElementById('maxResults');if (mr) mr.value = 10;
  const strict = document.getElementById('strictToggle'); if (strict) strict.checked = true;
  setSortMode('relevance', true);
  if (typeof updateQueryHint === 'function') updateQueryHint();

  const area = document.getElementById('resultsArea');
  if (area) area.innerHTML = `
    <div class="empty-state" id="emptyState">
      <div class="wordmark">Med<span>Search</span></div>
      <div class="wordmark-sub">RN · ${escHtml(APP_VERSION)}</div>
      <div class="empty-sub">${emptyHint()}</div>
    </div>`;
  setStatus('idle', 'Ready — choose sources and enter a query');

  if (assistantOpen) toggleAssistant();
  assistantHistory = [];
  renderAssistantMessages();

  document.getElementById('resultsScroll').scrollTo({top: 0, behavior: _reduceMotion.matches ? 'auto' : 'smooth'});
}

function handleSearchEvent(ev) {
  if (ev.type === 'mesh' && ev.mesh && ev.mesh.length) {
    const spelling = ev.mesh.filter(m => m.type === 'spelling');
    const mesh     = ev.mesh.filter(m => m.type !== 'spelling');
    const tag = m => `<button type="button" class="mesh-tag" data-term="${escHtml(m.text)}"
                        onclick="useMesh(this.dataset.term)">${escHtml(m.text)}</button>`;
    document.getElementById('meshSlot').innerHTML =
      (spelling.length ? '<div class="mesh-box"><span class="mesh-label">Did you mean</span>' +
                         spelling.map(tag).join('') + '</div>' : '') +
      (mesh.length ? '<div class="mesh-box"><span class="mesh-label">MeSH terms</span>' +
                     mesh.map(tag).join('') + '</div>' : '');
  }
  else if (ev.type === 'doi_lookup') {
    doiLookup = ev.dois.length;
  }
  else if (ev.type === 'source_start') {
    const n = ev.total;
    setStatus('searching', doiLookup
      ? `Looking up ${doiLookup} DOI${doiLookup === 1 ? '' : 's'} in ${n} source${n === 1 ? '' : 's'}…`
      : `Searching ${n} source${n === 1 ? '' : 's'}…`);
    document.getElementById('searchProgress').textContent = `· ${ev.done || 0} of ${n} sources done`;
    addSourcePlaceholder(ev.source);
  }
  else if (ev.type === 'article') {
    appendArticleCard(ev.source, ev.article);
    setRunningCount(allArticles.filter(Boolean).length);
  }
  else if (ev.type === 'oneliner') {
    patchOneliner(ev.idx, ev.text);
  }
  else if (ev.type === 'retraction') {
    patchRetraction(ev.idx, ev.retraction);
  }
  else if (ev.type === 'source_done') {
    if (!erroredSources.has(ev.source)) {
      finalizeSourceGroup(ev.source, ev.count, null, ev.note);
    }
    setRunningCount(ev.running_count);
    if (ev.total_sources) {
      document.getElementById('searchProgress').textContent =
        ev.done_sources < ev.total_sources ? `· ${ev.done_sources} of ${ev.total_sources} sources done` : '';
    }
    applyResultFilters();
  }
  else if (ev.type === 'source_error') {
    erroredSources.set(ev.source, ev.text);
    finalizeSourceGroup(ev.source, 0, ev.text);
  }
  else if (ev.type === 'doi_missing') {
    doiMissing = {count: ev.count, text: ev.text};
  }
  else if (ev.type === 'done') {
    setRunningCount(ev.count);
  }
  else if (ev.type === 'error') {
    setStatus('error', ev.text);
    fail(ev.text, 'The search failed');
  }
}

function setRunningCount(n) {
  document.getElementById('runningCount').textContent = n;
  document.getElementById('runningNoun').textContent = n === 1 ? 'article' : 'articles';
}

function addSourcePlaceholder(source) {
  const groups = document.getElementById('sourceGroups');
  const id = 'grp_' + source.replace(/\W/g,'');
  if (document.getElementById(id)) return;
  const grp = document.createElement('div');
  grp.className = 'source-group';
  grp.id = id;
  grp.innerHTML = `
    <div class="source-group-title">
      ${sourceIcon(source)} ${source}
      <span class="source-spinner" id="spin_${id}">searching…</span>
    </div>
    <div class="source-body" id="body_${id}"></div>`;
  groups.appendChild(grp);
}

function appendArticleCard(source, article) {
  const id   = 'grp_' + source.replace(/\W/g,'');
  const body = document.getElementById('body_' + id);
  if (!body) return;
  allArticles[article._idx] = article;
  const card = makeCard(article);
  card.id = 'card_' + article._idx;
  card.style.animation = 'fadeInUp 0.3s ease';
  body.appendChild(card);
}

function sortGroupsByDate() {
  const yearOf = card => {
    const idx = parseInt((card.id || '').replace('card_', ''), 10);
    const a = allArticles[idx];
    const y = a && a.year ? parseInt(String(a.year).slice(0, 4), 10) : NaN;
    return isNaN(y) ? -Infinity : y;
  };
  document.querySelectorAll('.source-body').forEach(body => {
    const cards = Array.from(body.querySelectorAll('.article-card'));
    if (cards.length < 2) return;
    cards.sort((a, b) => yearOf(b) - yearOf(a));
    cards.forEach(c => { c.style.animation = ''; body.appendChild(c); });
  });
}

const AI_SUMMARY_NOTE = 'Written by AI from the abstract. It can be wrong: check the paper.';

function retractionNote(kind) {
  if (kind === 'retracted') {
    return `<div class="retraction-note retracted" role="note"><strong>Retracted.</strong> This paper has been retracted; do not rely on its findings.</div>`;
  }
  if (kind === 'concern') {
    return `<div class="retraction-note concern" role="note"><strong>Expression of concern.</strong> The journal has published a concern about this paper.</div>`;
  }
  return '';
}

// Another source's record of a paper already shown says it was retracted.
function patchRetraction(idx, kind) {
  if (allArticles[idx]) allArticles[idx].retraction = kind;
  const card = document.getElementById('card_' + idx);
  if (!card) return;
  card.classList.toggle('is-retracted', kind === 'retracted');
  const old = card.querySelector('.retraction-note');
  if (old) old.remove();
  card.insertAdjacentHTML('afterbegin', retractionNote(kind));
}
function patchOneliner(idx, text) {
  if (allArticles[idx]) allArticles[idx].oneliner = text;
  const card = document.getElementById('card_' + idx);
  if (!card) return;
  let slot = card.querySelector('.ai-oneliner');
  if (!slot) {
    slot = document.createElement('div');
    slot.className = 'ai-oneliner';
    const anchor = card.querySelector('.article-authors')
                || card.querySelector('.article-meta')
                || card.querySelector('.article-title');
    if (anchor && anchor.parentNode) {
      anchor.parentNode.insertBefore(slot, anchor.nextSibling);
    } else {
      card.appendChild(slot);
    }
  }
  slot.title = AI_SUMMARY_NOTE;
  slot.innerHTML = `${ico('brain')} AI summary: ${escHtml(text)}`;
  slot.style.animation = 'fadeInUp 0.25s ease';
}

function finalizeSourceGroup(source, count, errorText, note) {
  const id   = 'grp_' + source.replace(/\W/g,'');
  const grp  = document.getElementById(id);
  if (!grp) return;
  const spin = document.getElementById('spin_' + id);
  const body = document.getElementById('body_' + id);

  if (errorText) {
    if (spin) spin.outerHTML = `<span class="source-count">0</span>`;
    if (body) body.innerHTML = `<div class="source-error"><svg class="ico" aria-hidden="true"><use href="#i-warning"/></svg> ${escHtml(errorText)}</div>`;
    return;
  }
  if (spin) spin.outerHTML = `<span class="source-count">${count}</span>`;
  if (count === 0 && body) {
    body.innerHTML = `<div class="source-empty">${escHtml(note || 'No results from this source.')}</div>`;
  } else if (note && body) {
    body.insertAdjacentHTML('afterbegin', `<div class="source-empty source-note">${escHtml(note)}</div>`);
  }
}

function finishSearch(query, isLoadMore) {
  searchRunning = false;
  setSearchButtonStop(false);
  searchAbortController = null;
  if (query) updateHistory(query);
  const n = allArticles.filter(Boolean).length;
  document.getElementById('searchProgress').textContent = '';
  setStatus('done', `Found ${n} unique article${n===1?'':'s'}`);

  document.querySelectorAll('.source-group').forEach(g => {
    const body = g.querySelector('.source-body');
    const spin = g.querySelector('.source-spinner');
    const cards = body ? body.querySelectorAll('.article-card').length : 0;
    const hasError = body && body.querySelector('.source-error');
    if (spin) spin.outerHTML = `<span class="source-count">${cards}</span>`;
    if (body && !body.children.length && !hasError) g.remove();
  });

  const problems = searchProblems(erroredSources, doiMissing, n);
  if (problems) fail(problems.text, problems.title);

  applyResultFilters();

  // A safety net: some sources' date order can't be trusted (Cochrane).
  if (sortMode === 'date') sortGroupsByDate();

  const anyErrors = document.querySelector('.source-error');
  if (n === 0 && !anyErrors) {
    document.getElementById('sourceGroups').innerHTML = `
      <div class="empty-state">
        <div class="empty-icon"><svg class="ico" aria-hidden="true"><use href="#i-search"/></svg></div>
        <div class="empty-title">No results found</div>
        <div class="empty-sub">${doiLookup ? 'Check the DOI for a typo.' : 'Try different keywords or expand the date range.'}</div>
      </div>`;
  }

  const addedSomething = !isLoadMore || (n > (window._countBeforeLoadMore || 0));
  window._countBeforeLoadMore = n;
  if (n > 0 && addedSomething && !doiLookup) {
    const perSource = parseInt(document.getElementById('maxResults').value) || 10;
    const groups = document.getElementById('sourceGroups');
    const wrap = document.createElement('div');
    wrap.id = 'loadMoreWrap';
    wrap.className = 'load-more-wrap';
    wrap.innerHTML =
      `<button class="load-more-btn" onclick="runMoreResults()">Find ${perSource} more per source ↓</button>`;
    groups.appendChild(wrap);
  } else if (isLoadMore && n > 0) {
    showToast('No more results to load.', 'green');
  }
}

function searchProblems(errored, missing, n) {
  const lines = [...errored].map(([src, text]) => `${src}: ${text}`);
  if (missing) lines.push(missing.text);
  if (!lines.length) return null;
  const title = errored.size === 1 ? `${[...errored.keys()][0]} returned no results`
              : errored.size       ? `${errored.size} sources returned no results`
              : missing.count === 1 ? 'DOI not found' : `${missing.count} DOIs not found`;
  const shown = !n ? '' : errored.size ? `\n\nThe other sources' results are shown.`
                                       : '\n\nThe papers that were found are shown.';
  return {title, text: lines.join('\n\n') + shown};
}

function runMoreResults() {
  window._countBeforeLoadMore = allArticles.filter(Boolean).length;
  runSearch(true);
}

function sourceIcon(s) {
  const icons = {
    'PubMed': 'journal', 'Cochrane': 'sources', 'Guidelines': 'guidelines',
    'ClinicalTrials.gov': 'flask', 'arXiv': 'preprint', 'Scopus': 'chart', 'Web of Science': 'globe',
  };
  return `<svg class="ico" aria-hidden="true"><use href="#i-${icons[s] || 'journal'}"/></svg>`;
}

function freeCopyButton(a) {
  if (a.access_kind !== 'open' || !a.access_link) return '';
  const reader = a.book && (a.book.bookshelf ? 'Read on Bookshelf'
                            : (a.book.openlibrary || a.book.google) ? 'Read free' : '');
  if (reader)
    return `<button class="link-btn open-access" onclick="openInAppBrowser('${escAttr(a.access_link)}', '${escAttr(a.title || 'Book')}')">${ico('preprint')} ${reader}</button>`;
  return `<button class="link-btn open-access" onclick="openPdf('${escAttr(a.access_link)}', '${escAttr(a.title || 'PDF')}')">${ico('preprint')} Read PDF</button>`;
}

// Open Library lends it, or Google Books shows some pages.
function borrowButton(a) {
  if (!a.book) return '';
  const title = escAttr(a.title || 'Book');
  let out = '';
  if (a.book.borrow)
    out += `<button class="link-btn doi" onclick="openInAppBrowser('${escAttr(a.book.borrow)}', '${title}')">${ico('library')} Borrow</button>`;
  if (a.book.preview)
    out += `<button class="link-btn doi" onclick="openInAppBrowser('${escAttr(a.book.preview)}', '${title}')">${ico('preprint')} Preview</button>`;
  return out;
}

// By ISBN, else title and first author. A chapter is catalogued as its book; '' when unknown.
function worldcatUrl(a) {
  const b = a.book || {};
  const isbn = (b.isbn || [])[0];
  const first = ((a.author_list || [])[0] || '').split(',')[0].trim();
  const q = isbn ? `bn:${isbn}`
          : b.kind === 'chapter' ? (b.title || '').trim()
          : [a.title || '', first].join(' ').trim();
  return q ? 'https://search.worldcat.org/search?' + new URLSearchParams({q}) : '';
}

// A chapter is asked as a chapter of its book; '' without an address, or a title or ISBN.
function libraryOpenUrl(a, lib) {
  const b = a.book || {};
  const base = ((lib && lib.openurl) || '').trim();
  const chapter = b.kind === 'chapter';
  const isbn = (b.isbn || [])[0];
  const bookTitle = (chapter ? b.title : a.title) || '';
  if (!base || (!isbn && !bookTitle.trim())) return '';
  const first = ((a.author_list || [])[0] || '').split(',')[0].trim();
  const year = /^\d{4}$/.test(String(a.year || '')) ? String(a.year) : '';
  const fields = [
    ['url_ver', 'Z39.88-2004'], ['ctx_ver', 'Z39.88-2004'],
    ['rft_val_fmt', 'info:ofi/fmt:kev:mtx:book'],
    ['rft.genre', chapter ? 'bookitem' : 'book'],
    ['rft.atitle', chapter ? a.title : ''], ['rft.btitle', bookTitle],
    ['rft.isbn', isbn], ['rft.aulast', first], ['rft.date', year],
    ['rft.pub', b.publisher], ['rft_id', a.doi ? `info:doi/${a.doi}` : ''],
  ].filter(([, v]) => v && String(v).trim())
   .map(([k, v]) => `${k}=${encodeURIComponent(String(v).trim())}`).join('&');
  const glue = !base.includes('?') ? '?' : /[?&]$/.test(base) ? '' : '&';
  return base + glue + fields;
}

function libraryButtons(a) {
  if (!a.book || a.book.bookshelf) return '';
  const title = escAttr(a.title || 'Book');
  const lib = activeLibrary();
  const own = libraryOpenUrl(a, lib);
  let out = own ? `<button class="link-btn doi" onclick="openInAppBrowser('${escAttr(own)}', '${title}')">${ico('library')} Get it at ${escHtml(lib.label || 'your library')}</button>` : '';
  const worldcat = worldcatUrl(a);
  if (worldcat)
    out += `<button class="link-btn doi" onclick="openInAppBrowser('${escAttr(worldcat)}', '${title}')">${ico('globe')} Find in a library</button>`;
  if (a.book.openlibrary)
    out += `<button class="link-btn doi" onclick="openInAppBrowser('${escAttr(a.book.openlibrary)}', '${title}')">${ico('external')} Open Library</button>`;
  return out;
}

function makeCard(a) {
  const card = document.createElement('div');
  card.className = 'article-card';

  const qClass = a.quartile ? `q${a.quartile[1].toLowerCase()}` : '';
  const qTag   = a.quartile ? `<span class="meta-tag ${qClass}">${escHtml(a.quartile)}</span>` : '';
  const cited  = a.cited_by ? `<span class="meta-tag cited">Cited: ${escHtml(a.cited_by)}</span>` : '';

  let links = freeCopyButton(a) + borrowButton(a);
  if (a.access_kind === 'doi' && a.access_link) {
    const hasProxy = !!currentProxyUrl();
    const doiHref = proxify(a.access_link);
    if (hasProxy) {
      // The built-in browser holds the proxy sign-in.
      links += `<button class="link-btn doi" onclick="openInAppBrowser('${escAttr(doiHref)}', '${escAttr(a.title || 'Article')}')">${ico('library')} DOI (via library)</button>`;
    } else {
      links += `<a class="link-btn doi" href="${escHtml(doiHref)}" target="_blank">${ico('external')} DOI</a>`;
    }
  }
  if (a.scihub && a.scihub.length) {
    // older results hold a single string
    const mirrors = Array.isArray(a.scihub) ? a.scihub : [a.scihub];
    const primary = mirrors[0];
    const alts = mirrors.slice(1);
    const titleAttr = escAttr(a.title || 'PDF');
    if (alts.length) {
      const altsHtml = alts.map(u => {
        let host = u;
        try { host = new URL(u).hostname; } catch(_) {}
        return `<button class="scihub-alt-item" onclick="openPdf('${escAttr(u)}', '${titleAttr}')">${escHtml(host)}</button>`;
      }).join('');
      links += `<span class="scihub-group">
        <button class="link-btn scihub" onclick="openPdf('${escAttr(primary)}', '${titleAttr}')">Sci-Hub</button><button class="scihub-alt-toggle" onclick="toggleScihubAlts(event, ${a._idx})" title="Other mirrors">▾</button>
        <span class="scihub-alts" id="scihub_alts_${a._idx}">
          <div class="scihub-alts-label">If this doesn't work, try:</div>
          ${altsHtml}
        </span>
      </span>`;
    } else {
      links += `<button class="link-btn scihub" onclick="openPdf('${escAttr(primary)}', '${titleAttr}')">Sci-Hub</button>`;
    }
  }
  if (a.pmid)
    links += `<a class="link-btn doi" href="https://pubmed.ncbi.nlm.nih.gov/${encodeURIComponent(a.pmid)}/" target="_blank">PubMed</a>`;
  if (a.nct_id)
    links += `<a class="link-btn doi" href="https://clinicaltrials.gov/study/${encodeURIComponent(a.nct_id)}" target="_blank">ClinicalTrials</a>`;
  links += libraryButtons(a);

  const citeBtn = a.doi
    ? `<button class="link-btn cite-btn" onclick="openCitations(${a._idx})">${ico('cite')} Citations</button>`
    : '';
  const explainBtn = `<button class="link-btn explain-btn${a.doi ? '' : ' push-right'}" onclick="openExplain(${a._idx})">${ico('brain')} Explain</button>`;
  const zoteroBtn = `<button class="link-btn zotero-btn" onclick="sendSingleToZotero(${a._idx}, event)" title="Save to Zotero">${ico('download')} Zotero</button>`;

  const typeTags = (a.pub_types || [])
    .map(t => `<span class="meta-tag ptype">${escHtml(t)}</span>`).join(' ');
  if (a.retraction === 'retracted') card.classList.add('is-retracted');
  const retraction = retractionNote(a.retraction);
  const abstract = a.abstract || '';
  const oneliner = a.oneliner
    ? `<div class="ai-oneliner" title="${AI_SUMMARY_NOTE}">${ico('brain')} AI summary: ${escHtml(a.oneliner)}</div>` : '';

  card.innerHTML = `
    ${retraction}
    <div class="article-title">${escHtml(a.title)}</div>
    <div class="article-meta">
      ${typeTags}
      ${a.journal ? `<span class="meta-tag journal">${escHtml(a.journal)}</span>` : ''}
      ${a.year    ? `<span class="meta-tag year">${escHtml(a.year)}</span>` : ''}
      ${qTag} ${cited}
    </div>
    ${a.authors ? `<div class="article-authors">${escHtml(a.authors)}</div>` : ''}
    ${oneliner}
    ${abstract ? `
      <div class="article-abstract" id="abs_${a._idx}">${escHtml(abstract)}</div>
      <button class="expand-btn" id="expbtn_${a._idx}"
        onclick="toggleAbstract(${a._idx})">Show more ▾</button>`
      : (a.abstract_note ? `<div class="abstract-note">${escHtml(a.abstract_note)}</div>` : '')}
    <div class="article-links">${links} ${citeBtn} ${explainBtn} ${zoteroBtn}</div>`;
  return card;
}

function toggleAbstract(idx) {
  const el  = document.getElementById('abs_'    + idx);
  const btn = document.getElementById('expbtn_' + idx);
  el.classList.toggle('expanded');
  btn.textContent = el.classList.contains('expanded') ? 'Show less ▴' : 'Show more ▾';
}

// ── AI Synthesis ──
let synthesisEventSource = null;

function openSynthesis() {
  if (!allArticles.length) { fail('Run a search first.'); return; }
  const panel = document.getElementById('synthesisPanel');
  const text  = document.getElementById('synthesisText');
  if (synthesisEventSource) { synthesisEventSource.close(); synthesisEventSource = null; }
  panel.getAnimations().forEach(x => x.cancel());   // a slide-out still running
  panel.classList.add('open');
  if (_sheetsSlide() || _sheetsCentred()) _sheetIn(panel);
  setMd(text, '');
  synthesisOpen = true;
  document.getElementById('synthesisStopBtn').style.display = '';

  const es = new EventSource(withToken('/synthesis'));
  synthesisEventSource = es;
  es.onmessage = e => {
    const d = JSON.parse(e.data);
    if (d.type === 'chunk') { setMd(text, text._raw + d.text); }
    if (d.type === 'done')  { es.close(); synthesisEventSource = null; document.getElementById('synthesisStopBtn').style.display = 'none'; }
    if (d.type === 'error') {
      es.close(); synthesisEventSource = null;
      closeSynthesis();
      fail(d.text, "Couldn't write the synthesis");
      return;
    }
    document.getElementById('synthesisPanel').scrollTop = 9999;
  };
  es.onerror = () => {
    es.close(); synthesisEventSource = null;
    document.getElementById('synthesisStopBtn').style.display = 'none';
    if (!text._raw) { closeSynthesis(); fail('The connection to MedSearch dropped. Try again.', "Couldn't write the synthesis"); }
  };
}

function stopSynthesis() {
  const stopping = !!synthesisEventSource;
  if (synthesisEventSource) {
    synthesisEventSource.close();
    synthesisEventSource = null;
  }
  const text = document.getElementById('synthesisText');
  if (synthesisEventSource === null && stopping && text && text._raw) {
    setMd(text, text._raw + '\n\n— stopped —');
  }
  document.getElementById('synthesisStopBtn').style.display = 'none';
}

function closeSynthesis() {
  stopSynthesis();
  const panel = document.getElementById('synthesisPanel');
  const a = (_sheetsSlide() || _sheetsCentred()) && panel.classList.contains('open') ? _sheetOut(panel) : null;
  synthesisOpen = false;
  if (a) a.onfinish = () => { if (!synthesisOpen) panel.classList.remove('open'); };
  else panel.classList.remove('open');
}

let aiEnabled = MS.aiOn;
let aiHasKey = MS.hasAiKey;
let assistantOpen = false;

// ── The AI: provider, switch, assistant ──
// A provider with no key is never swapped for another silently.
const AI_PROVIDERS = {
  anthropic:  {label: 'Anthropic'},
  openrouter: {label: 'OpenRouter'},
  local:      {label: 'Local model'},
};
let localModel = '';       // kept listed while its server is off
let localRuns = 'medsearch';
let builtinModel = '';
let builtin = {available: !!MS.builtinAvailable, models: []};
let aiProvider = AI_PROVIDERS[MS.aiProvider] ? MS.aiProvider : 'anthropic';

function renderAiProvider() {
  document.querySelectorAll('#aiProviderToggle .sort-opt').forEach(b => {
    const on = b.dataset.provider === aiProvider;
    b.classList.toggle('active', on);
    b.setAttribute('aria-checked', on ? 'true' : 'false');
    b.setAttribute('role', 'radio');
  });
  const anth = document.getElementById('anthropicKeyField');
  const orr  = document.getElementById('openrouterKeyField');
  const mod  = document.getElementById('openrouterModelField');
  if (anth) anth.hidden = aiProvider !== 'anthropic';
  if (orr)  orr.hidden  = aiProvider !== 'openrouter';
  if (mod)  mod.hidden  = aiProvider !== 'openrouter';
  const local = aiProvider === 'local';
  const inside = local && builtin.available && localRuns === 'medsearch';
  const show = {localRunsField: local && builtin.available, builtinField: inside,
                localAiField: local && !inside, localModelField: local && !inside};
  for (const [id, on] of Object.entries(show)) {
    const el = document.getElementById(id);
    if (el) el.hidden = !on;
  }
  document.querySelectorAll('#localRunsToggle .sort-opt').forEach(b => {
    const on = b.dataset.runs === localRuns;
    b.classList.toggle('active', on);
    b.setAttribute('aria-checked', on ? 'true' : 'false');
    b.setAttribute('role', 'radio');
  });
  const small = document.querySelector('#aiSwitchText small');
  if (small) small.textContent = 'Summaries, synthesis, Explain and the assistant'
    + (aiHasKey ? `, through ${local ? 'your local model' : `your ${AI_PROVIDERS[aiProvider].label} key`}` : '');
  const hint = document.getElementById('aiKeyHint');
  if (hint) hint.textContent = _aiNeeds();
}
function _aiNeeds() {
  return aiProvider === 'local' ? 'Needs a local model: pick one in Settings.'
                                : 'AI isn’t set up yet. In Settings, pick a free local model, or add an Anthropic or OpenRouter API key.';
}

// The saved model stays listed while the server is off, so Save doesn't lose it.
let _localAsked = 0;
async function loadLocalModels() {
  const sel = document.getElementById('set_local_model');
  const state = document.getElementById('localModelState');
  if (!sel || !state) return;
  const asked = ++_localAsked;
  const chosen = sel.value || localModel;
  state.textContent = 'Looking for models…';
  let res;
  try {
    res = await (await fetch('/ai/local/models', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({url: document.getElementById('set_local_url').value.trim()})
    })).json();
  } catch (e) {
    res = {ok: false, message: 'MedSearch did not answer.'};
  }
  if (asked !== _localAsked) return;
  const models = res.ok ? res.models : [];
  const options = models.map(m => [m.name, m.name]);
  if (chosen && !models.some(m => m.name === chosen))
    options.unshift([chosen, res.ok ? `${chosen} (not on this server)` : chosen]);
  sel.innerHTML = options.length
    ? options.map(([v, text]) => `<option value="${escHtml(v)}">${escHtml(text)}</option>`).join('')
    : '<option value="">No model</option>';
  if (chosen) sel.value = chosen;
  state.textContent = !res.ok ? res.message
    : models.length ? '' : 'The server is on, but has no downloaded model yet. Download one in its app.';
}
function setAiProvider(value) {
  if (!AI_PROVIDERS[value]) return;
  aiProvider = value;
  renderAiProvider();
  if (value === 'local') _loadLocal();
}
function setLocalRuns(value) {
  localRuns = value === 'server' ? 'server' : 'medsearch';
  renderAiProvider();
  _loadLocal();
}
function _loadLocal() {
  if (builtin.available && localRuns === 'medsearch') loadBuiltin(); else loadLocalModels();
}

// The models MedSearch runs itself: downloaded here, with progress while the panel is open.
function _gb(n) { return (n / 1e9).toFixed(1) + ' GB'; }
let _builtinTimer = null;
async function loadBuiltin(action, id) {
  let res;
  try {
    res = await (await fetch(action ? `/ai/builtin/${action}` : '/ai/builtin', action ? {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({id})} : {})).json();
  } catch (e) {
    fail('MedSearch did not answer.', "Couldn't reach the model");
    return;
  }
  if (res.ok === false) fail(res.message, "Couldn't download the model");
  if (!res.models) return;
  builtin = res;
  const have = res.models.filter(m => m.downloaded).map(m => m.id);
  if (!have.includes(builtinModel)) builtinModel = have.includes(res.recommended) ? res.recommended : (have[0] || '');
  renderBuiltin();
  clearTimeout(_builtinTimer);
  const busy = res.models.some(m => m.download && ['downloading', 'checking'].includes(m.download.state));
  const open = document.getElementById('settingsOverlay').classList.contains('open');
  if (busy && open) _builtinTimer = setTimeout(() => loadBuiltin(), 1000);
}
function renderBuiltin() {
  const wrap = document.getElementById('builtinList');
  if (!wrap) return;
  // While only the numbers move, the rows stay: a redraw would swallow a click on Stop.
  const shape = JSON.stringify([builtinModel, builtin.models.map(m => [m.id, m.downloaded, (m.download || {}).state, (m.download || {}).error])]);
  if (shape === renderBuiltin.shape && wrap.children.length) {
    builtin.models.forEach((m, i) => {
      const d = m.download || {}, row = wrap.children[i];
      const pct = d.total ? Math.floor(100 * d.done / d.total) : 0;
      const bar = row && row.querySelector('progress'), label = row && row.querySelector('.builtin-pct');
      if (bar) bar.value = pct;
      if (label) label.textContent = pct + '%';
    });
    return;
  }
  renderBuiltin.shape = shape;
  wrap.innerHTML = builtin.models.map(m => {
    const d = m.download || {};
    const id = escAttr(m.id);
    let right;
    if (m.downloaded) {
      right = `<span class="proxy-status set">✓ downloaded</span>
        <button class="proxy-edit" type="button" onclick="deleteBuiltin('${id}')">Delete</button>`;
    } else if (d.state === 'downloading') {
      const pct = d.total ? Math.floor(100 * d.done / d.total) : 0;
      right = `<progress max="100" value="${pct}" aria-label="Downloading ${escHtml(m.name)}"></progress>
        <span class="proxy-status builtin-pct">${pct}%</span>
        <button class="proxy-edit" type="button" onclick="loadBuiltin('stop', '${id}')">Stop</button>`;
    } else if (d.state === 'checking') {
      right = `<span class="proxy-status unset">checking…</span>`;
    } else {
      right = `<button class="proxy-edit" type="button" onclick="loadBuiltin('download', '${id}')">${d.done ? 'Go on' : 'Download'}</button>`;
    }
    const fits = m.retired ? ' · no longer offered' : m.id === builtin.recommended ? ' · best for this computer' : '';
    return `<div class="proxy-row builtin-row">
      <input type="radio" name="builtinPick" class="proxy-active" ${m.id === builtinModel ? 'checked' : ''}
             ${m.downloaded ? '' : 'disabled'} onchange="builtinModel = '${id}'"
             title="${m.downloaded ? 'Use this model' : 'Download it first'}">
      <span class="proxy-name">${escHtml(m.name)}</span>
      <span class="builtin-meta">${_gb(m.size)} · for ${m.ram} GB computers${fits}</span>
      ${right}
      ${d.state === 'error' ? `<div class="settings-hint">${escHtml(d.error)}</div>` : ''}
    </div>`;
  }).join('');
}
async function deleteBuiltin(id) {
  const m = builtin.models.find(x => x.id === id);
  const yes = await ask({title: `Delete ${m.name}?`,
    text: `It frees ${_gb(m.size)}. To use it again, it has to be downloaded again.`,
    okLabel: 'Delete', danger: true});
  if (yes) loadBuiltin('delete', id);
}
renderAiProvider();

// Without a key, Settings opens and the switch stays off.
function setAI(on) {
  if (on && !aiHasKey && !aiEnabled) {
    const sw = document.getElementById('aiSwitch');
    if (sw) sw.checked = false;
    fail(_aiNeeds());
    closePanels(true);
    openSettings();
    return;
  }
  if (on === aiEnabled) return;
  aiEnabled = on;
  applyAIState();
  fetch('/ai/toggle', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({enabled: aiEnabled})
  }).catch(() => {});
  showToast(aiEnabled ? 'AI features enabled.' : 'AI features turned off.', aiEnabled ? 'green' : null);
}
function toggleAI() { setAI(!aiEnabled); }

function applyAIState() {
  const badge = document.getElementById('aiBadge');
  if (badge) {
    document.getElementById('aiBadgeLabel').textContent = aiEnabled ? 'AI on' : 'AI off';
    badge.classList.toggle('ai-on', aiEnabled);
    badge.classList.toggle('ai-off', !aiEnabled);
  }
  const sw = document.getElementById('aiSwitch');
  if (sw) sw.checked = aiEnabled;
  const keyHint = document.getElementById('aiKeyHint');
  if (keyHint) keyHint.hidden = !!aiHasKey;
  const dockAssistant = document.getElementById('dockAssistant');
  if (dockAssistant) dockAssistant.hidden = !aiEnabled;
  if (!aiEnabled && assistantOpen) toggleAssistant();
  document.querySelectorAll('.ai-synthesis-btn').forEach(b => {
    b.style.display = aiEnabled ? '' : 'none';
  });
}

// The limit saves at once; at $0 spending stops before the first call.
let _aiCapSaving = null;
function _aiCapFields() {
  const sw = document.getElementById('aiCapSwitch');
  const amount = document.getElementById('set_ai_cap');
  return sw && amount ? {sw, amount} : null;
}
function _showAICap(capOn, amount, cost, overCap) {
  const f = _aiCapFields();
  if (!f) return;
  f.sw.checked = !!capOn;
  f.amount.value = Number.isFinite(amount) ? amount : 0;
  f.amount.disabled = !capOn;
  const row = document.getElementById('aiCapRow');
  if (row) row.classList.toggle('off', !capOn);
  const state = document.getElementById('aiCapState');
  if (state) {
    if (aiProvider === 'local') state.textContent = 'Not used now: a local model is free.';
    else if (!capOn) state.textContent = 'No limit.';
    else if (overCap) state.textContent = 'Reached: the AI is paused until you raise it.';
    else state.textContent = `$${(Math.max(0, amount - (cost || 0))).toFixed(2)} left this month.`;
  }
}
async function saveAICap() {
  const f = _aiCapFields();
  if (!f) return;
  const capOn = f.sw.checked;
  let amount = parseFloat(f.amount.value);
  if (!Number.isFinite(amount) || amount < 0) amount = 0;
  f.amount.value = amount;
  f.amount.disabled = !capOn;
  try {
    _aiCapSaving = fetch('/settings', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ai_monthly_cap: amount, ai_cap_on: capOn})
    });
    const res = await (await _aiCapSaving).json();
    if (!res.ok) throw new Error(res.message || 'not saved');
  } catch (e) {
    fail('The limit could not be saved: ' + (e.message || e));
    return;
  }
  loadUsage();
}

async function loadUsage() {
  const el = document.getElementById('aiSpend');
  if (!el) return;
  try {
    const u = await (await fetch('/usage')).json();
    const jobs = Object.entries(u.calls || {})
      .sort((a, b) => b[1] - a[1])
      .map(([name, n]) => `${n} ${name}`)
      .join(' · ');
    el.textContent = `$${(u.cost || 0).toFixed(2)}` + (jobs ? `  —  ${jobs}` : '  —  nothing yet');
    el.classList.toggle('over', !!u.over_cap);
    _showAICap(!!u.cap_on, Number(u.cap_amount) || 0, u.cost || 0, !!u.over_cap);
  } catch (e) {
    el.textContent = 'not available';
  }
}

let assistantHistory = [];      // [{role, content}, ...]
let assistantStreaming = false;
let assistantSuggestionsLoaded = false;

function toggleAssistant() {
  assistantOpen = !assistantOpen;
  const panel  = document.getElementById('assistantPanel');
  document.getElementById('dockAssistant').classList.toggle('on', assistantOpen);
  if (assistantOpen) {
    panel.getAnimations().forEach(x => x.cancel());   // a slide-out still running
    panel.classList.remove('closing');
    panel.classList.add('open');
    if (_sheetsSlide() || _sheetsCentred()) _sheetIn(panel);
    renderAssistantMessages();
    loadAssistantSuggestions();
    setTimeout(() => document.getElementById('assistantInput').focus(), 100);
  } else {
    const a = (_sheetsSlide() || _sheetsCentred()) ? _sheetOut(panel) : null;
    if (a) a.onfinish = () => { if (!assistantOpen) panel.classList.remove('open'); };
    else panel.classList.remove('open');
  }
}

function renderAssistantMessages() {
  const box = document.getElementById('assistantMessages');
  if (!assistantHistory.length) {
    box.innerHTML = `<div class="assistant-empty">
      <span class="big">${ico('assistant')}</span>
      Ask me about your current search results, or any clinical question.
      I'll ground answers in the papers you've found and cite them by number.
    </div>`;
    return;
  }
  box.innerHTML = assistantHistory.map(m =>
    `<div class="msg ${m.role}">${m.role==='assistant' ? linkifyCites(m.content) : escHtml(m.content)}</div>`
  ).join('');
  box.scrollTop = box.scrollHeight;
}

function linkifyCites(text) {
  return renderMd(text).replace(/\[(\d+)\]/g, (m, n) =>
    `<span class="cite-ref" onclick="jumpToCard(${parseInt(n)-1})">[${n}]</span>`);
}

function jumpToCard(idx) {
  const card = document.getElementById('card_' + idx);
  if (card) {
    card.scrollIntoView({behavior:'smooth', block:'center'});
    card.style.transition = 'background 0.3s';
    const orig = card.style.background;
    card.style.background = 'var(--accent-tint)';
    setTimeout(() => { card.style.background = orig; }, 1200);
  }
}

async function loadAssistantSuggestions() {
  const wrap = document.getElementById('assistantSuggestions');
  if (!allArticles.filter(Boolean).length) { wrap.innerHTML = ''; return; }
  if (assistantSuggestionsLoaded) return;
  wrap.innerHTML = '<div class="suggestions-label">Thinking of questions…</div>';
  try {
    const res  = await fetch('/assistant/suggestions');
    const data = await res.json();
    if (data.suggestions && data.suggestions.length) {
      wrap.innerHTML = '<div class="suggestions-label">Suggested questions</div>' +
        data.suggestions.map(s =>
          `<button class="suggestion-chip" onclick="useSuggestion('${escAttr(s)}')">${escHtml(s)}</button>`
        ).join('');
      assistantSuggestionsLoaded = true;
    } else {
      wrap.innerHTML = '';
    }
  } catch(e) { wrap.innerHTML = ''; }
}

function useSuggestion(text) {
  document.getElementById('assistantInput').value = text;
  document.getElementById('assistantSuggestions').innerHTML = '';
  sendAssistantMessage();
}

function sendAssistantMessage() {
  const input = document.getElementById('assistantInput');
  const text  = input.value.trim();
  if (!text || assistantStreaming) return;

  document.getElementById('assistantSuggestions').innerHTML = '';

  assistantHistory.push({role:'user', content:text});
  input.value = '';
  input.style.height = 'auto';
  renderAssistantMessages();

  assistantHistory.push({role:'assistant', content:''});
  const msgIndex = assistantHistory.length - 1;
  renderAssistantMessages();

  const box = document.getElementById('assistantMessages');
  const typing = document.createElement('div');
  typing.className = 'msg-typing';
  typing.id = 'assistantTyping';
  typing.innerHTML = `${ico('assistant')} thinking…`;
  box.appendChild(typing);
  box.scrollTop = box.scrollHeight;

  assistantStreaming = true;
  document.getElementById('assistantSend').disabled = true;

  fetch('/assistant/chat', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({messages: assistantHistory.slice(0, -1)})
  }).then(response => {
    const reader  = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    const typingEl = document.getElementById('assistantTyping');
    if (typingEl) typingEl.remove();

    function pump() {
      return reader.read().then(({done, value}) => {
        if (done) { finishAssistantMessage(); return; }
        buffer += decoder.decode(value, {stream:true});
        const parts = buffer.split('\n\n');
        buffer = parts.pop();
        for (const part of parts) {
          const line = part.trim();
          if (!line.startsWith('data:')) continue;
          try {
            const d = JSON.parse(line.slice(5).trim());
            if (d.type === 'chunk' && assistantHistory[msgIndex]) {
              assistantHistory[msgIndex].content += d.text;
              updateStreamingBubble(msgIndex);
            } else if (d.type === 'error') {
              _assistantFailed(msgIndex, d.text);
            }
          } catch(e) {}
        }
        return pump();
      });
    }
    return pump();
  }).catch(e => {
    _assistantFailed(msgIndex, 'Connection error: ' + e.message);
    finishAssistantMessage();
  });
}

// Dropped from the conversation, so it is not sent back as context.
function _assistantFailed(msgIndex, text) {
  if (assistantHistory[msgIndex] && assistantHistory[msgIndex].role === 'assistant')
    assistantHistory.splice(msgIndex, 1);
  renderAssistantMessages();
  fail(text, "The assistant couldn't answer");
}

function updateStreamingBubble(msgIndex) {
  const box = document.getElementById('assistantMessages');
  const bubbles = box.querySelectorAll('.msg.assistant');
  const last = bubbles[bubbles.length - 1];
  if (last) {
    last.innerHTML = linkifyCites(assistantHistory[msgIndex].content);
    box.scrollTop = box.scrollHeight;
  }
}

function finishAssistantMessage() {
  assistantStreaming = false;
  document.getElementById('assistantSend').disabled = false;
  const t = document.getElementById('assistantTyping');
  if (t) t.remove();
  renderAssistantMessages();
}

function resetAssistantSuggestions() {
  assistantSuggestionsLoaded = false;
}

// The splash hides the window until this call; pywebview's bridge arrives after load.
function tellWindowReady() {
  try { window.pywebview.api.page_ready(); } catch (e) { /* a browser tab: no splash */ }
}
if (window.pywebview && window.pywebview.api && window.pywebview.api.page_ready) tellWindowReady();
else window.addEventListener('pywebviewready', tellWindowReady, {once: true});

// ── The phone: the sources chip in its own pill above the dock ──
// Moved, not duplicated: it keeps its state and handlers.
const _phoneQuery = window.matchMedia('(max-width: 700px)');
function placeSourcesChip() {
  const chip = document.getElementById('dockSources');
  const host = document.getElementById('phoneSourcesHost');
  const bar = document.getElementById('topbar');
  if (!chip || !host || !bar) return;
  if (_phoneQuery.matches) {
    if (chip.parentElement !== host) { host.appendChild(chip); host.hidden = false; }
  } else if (chip.parentElement === host) {
    bar.insertBefore(chip, document.getElementById('searchBtn'));
    host.hidden = true;
  }
}
try { _phoneQuery.addEventListener('change', placeSourcesChip); } catch (e) { /* an old engine */ }

document.addEventListener('DOMContentLoaded', () => {
  placeSourcesChip();
  const ai = document.getElementById('assistantInput');
  if (ai) ai.addEventListener('input', () => {
    ai.style.height = 'auto';
    ai.style.height = Math.min(ai.scrollHeight, 110) + 'px';
  });
});

// ── Explain ──
// One at a time: closing stops its stream, so two papers never share text.
let _explainSource = null;
function openExplain(idx) {
  const a = allArticles[idx];
  if (!a) return;
  if (_explainSource) { _explainSource.close(); _explainSource = null; }
  document.getElementById('explainTitle').textContent = a.title;
  setMd(document.getElementById('explainText'), '');
  openOverlay('explainOverlay');

  const es = new EventSource(withToken('/explain/' + idx));
  _explainSource = es;
  es.onmessage = e => {
    if (_explainSource !== es) { es.close(); return; }
    const d = JSON.parse(e.data);
    if (d.type === 'chunk') { const el = document.getElementById('explainText'); setMd(el, el._raw + d.text); }
    if (d.type === 'done')  { es.close(); }
    if (d.type === 'error') { es.close(); closeExplain(); fail(d.text, "Couldn't explain this paper"); }
  };
  es.onerror = () => {
    es.close();
    if (_explainSource !== es) return;
    if (!document.getElementById('explainText')._raw) {
      closeExplain(); fail('The connection to MedSearch dropped. Try again.', "Couldn't explain this paper");
    }
  };
}

function closeExplain() {
  if (_explainSource) { _explainSource.close(); _explainSource = null; }
  closeOverlay('explainOverlay');
}

// ── Citation graph ──
function openCitations(idx) {
  const a = allArticles[idx];
  if (!a) return;
  document.getElementById('citeTitle').textContent =
    'Citation graph · ' + (a.title.length > 70 ? a.title.slice(0,70)+'…' : a.title);
  document.getElementById('citeBody').innerHTML =
    '<div class="cite-loading">Fetching references & citing papers (PubMed, Scopus, OpenAlex, OpenCitations)…</div>';
  openOverlay('citeOverlay');

  fetch('/citations/' + idx)
    .then(r => r.json())
    .then(data => renderCitations(data, a))
    .catch(e => { closeCitations(); fail(e.message, "Couldn't load the citation graph"); });
}

function closeCitations() {
  closeOverlay('citeOverlay');
}

// ── PDF viewer (PDF.js) ──
let pdfDoc = null;
let pdfScale = 1.0;
let pdfFitScale = 1.0;
let pdfBytes = null;        // raw PDF data (for Save)
let pdfFilename = 'article.pdf';

function _slugifyPdfName(title) {
  const base = (title || 'article').replace(/[^a-z0-9]+/gi, '_')
                 .replace(/^_+|_+$/g, '').slice(0, 60).toLowerCase();
  return (base || 'article') + '.pdf';
}

// A closed or replaced load is aborted, and whatever it still brings back does nothing.
let _pdfLoad = 0, _pdfAbort = null;
function openPdf(url, title) {
  const load = ++_pdfLoad;
  if (_pdfAbort) _pdfAbort.abort();
  _pdfAbort = typeof AbortController === 'function' ? new AbortController() : null;
  const current = () => load === _pdfLoad;
  const loading = document.getElementById('pdfLoading');
  const titleEl = document.getElementById('pdfTitle');
  const extLink = document.getElementById('pdfOpenExternal');
  const container = document.getElementById('pdfCanvasContainer');
  const zoomCtl = document.getElementById('pdfZoomControls');

  titleEl.textContent = title || 'PDF';
  extLink.onclick = () => openInAppBrowser(url, title || 'Article');
  pdfFilename = _slugifyPdfName(title);
  pdfBytes = null;
  const _saveBtn = document.getElementById('pdfSaveBtn');
  if (_saveBtn) _saveBtn.style.display = '';
  container.style.display = 'none';
  container.innerHTML = '';
  zoomCtl.style.display = 'none';
  loading.style.display = 'flex';
  // Sci-Hub takes two hops (page → embedded PDF).
  const isScihub = /sci-hub/i.test(url);
  document.getElementById('pdfLoadingText').textContent =
    isScihub ? 'Fetching from Sci-Hub…' : 'Loading PDF…';
  const oldErr = document.getElementById('pdfErrorPanel');
  if (oldErr) oldErr.remove();

  openOverlay('pdfOverlay');

  if (!window.pdfjsLib) {
    openInAppBrowser(url, title);
    return;
  }

  const proxyUrl = '/pdf_proxy?url=' + encodeURIComponent(url);

  fetch(proxyUrl, _pdfAbort ? {signal: _pdfAbort.signal} : {})
    .then(async res => {
      if (!current()) return null;
      const ct = res.headers.get('Content-Type') || '';
      if (!res.ok || !ct.includes('pdf')) {
        // Paywalled, login-gated or JS-rendered: only the browser can read it.
        openInAppBrowser(url, title);
        return null;
      }
      return res.arrayBuffer();
    })
    .then(async buf => {
      if (!buf || !current()) return;
      pdfBytes = buf.slice(0);          // a copy for Save: getDocument consumes it
      try {
        pdfDoc = await pdfjsLib.getDocument({data: buf}).promise;
        loading.style.display = 'none';
        container.style.display = 'flex';
        zoomCtl.style.display = 'flex';
        await computeFitScale();
        pdfScale = pdfFitScale;
        await renderAllPages();
      } catch(e) {
        if (current()) openInAppBrowser(url, title);
      }
    })
    .catch(e => { if (current()) openInAppBrowser(url, title); });
}

// Via /save_pdf: a download link would show the PDF in place of the whole window.
async function savePdf(retried) {
  if (!pdfBytes) { fail('PDF still loading — try again in a moment.'); return; }
  try {
    const res = await fetch('/save_pdf?name=' + encodeURIComponent(pdfFilename), {
      method: 'POST',
      headers: {'Content-Type': 'application/pdf'},
      body: pdfBytes
    });
    const data = await res.json().catch(() => ({}));
    if (data.need_folder && !retried) {         // iOS, no folder picked yet
      if (await pickExportFolder()) return savePdf(true);
      fail('Pick a folder, such as Downloads, for MedSearch to save PDFs in.', 'PDF not saved');
      return;
    }
    if (!res.ok || !data.name) {
      fail(data.error || `MedSearch answered ${res.status}.`, "Couldn't save the PDF");
      return;
    }
    showToast(`Saved to ${data.folder || 'Downloads'}: ${data.name}`, 'green');
  } catch(e) {
    fail('Could not save the PDF: ' + e.message, "Couldn't save the PDF");
  }
}

async function computeFitScale() {
  if (!pdfDoc) return;
  const page = await pdfDoc.getPage(1);
  const unscaled = page.getViewport({scale: 1});
  const body = document.getElementById('pdfBody');
  // minus container padding (16px each side) and a little margin
  const avail = body.clientWidth - 44;
  pdfFitScale = Math.max(0.3, avail / unscaled.width);
}

async function renderAllPages() {
  const container = document.getElementById('pdfCanvasContainer');
  container.innerHTML = '';
  updateZoomLabel();
  if (!pdfDoc) return;
  const dpr = window.devicePixelRatio || 1;
  for (let n = 1; n <= pdfDoc.numPages; n++) {
    const page = await pdfDoc.getPage(n);
    const viewport = page.getViewport({scale: pdfScale});
    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d');
    canvas.width  = Math.floor(viewport.width  * dpr);
    canvas.height = Math.floor(viewport.height * dpr);
    canvas.style.width  = Math.floor(viewport.width)  + 'px';
    canvas.style.height = Math.floor(viewport.height) + 'px';
    container.appendChild(canvas);
    await page.render({
      canvasContext: ctx,
      viewport,
      transform: dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : null
    }).promise;
  }
}

function updateZoomLabel() {
  const lvl = document.getElementById('pdfZoomLevel');
  if (lvl) lvl.textContent = Math.round(pdfScale * 100) + '%';
}

let _pdfRerenderTimer = null;
function pdfZoom(dir) {
  const step = 0.2;
  pdfScale = Math.max(0.2, pdfScale + dir * step);
  updateZoomLabel();
  clearTimeout(_pdfRerenderTimer);
  _pdfRerenderTimer = setTimeout(renderAllPages, 120);
}

async function pdfFitWidth() {
  await computeFitScale();
  pdfScale = pdfFitScale;
  updateZoomLabel();
  renderAllPages();
}

function closePdf() {
  _pdfLoad++;
  if (_pdfAbort) { _pdfAbort.abort(); _pdfAbort = null; }
  closeOverlay('pdfOverlay');
  const container = document.getElementById('pdfCanvasContainer');
  container.innerHTML = '';
  const saveBtn = document.getElementById('pdfSaveBtn');
  if (saveBtn) saveBtn.style.display = '';
  pdfDoc = null;
  pdfBytes = null;
}

function renderCitations(data, article) {
  const body = document.getElementById('citeBody');

  if (data.error) {
    closeCitations();
    fail(data.error === 'no_doi' ? data.message : data.error, "Couldn't load the citation graph");
    return;
  }

  const refs = data.references || [];
  const cits = data.citations || [];

  if (!refs.length && !cits.length) {
    // The source note stays: "nothing found" means little if a source failed.
    body.innerHTML = `<div class="cite-error">
      No references or citing papers found for this article.<br>
      <span style="font-size:0.75rem;color:var(--text3)">
      Coverage is best for articles with a Crossref DOI; very recent or niche papers may not be indexed yet.</span>
    </div>
    <div class="cite-note">${citeSourcesNote(data.cit_sources)}</div>`;
    return;
  }

  const graphSvg = buildCiteGraph(article, refs, cits);

  const refList = refs.length
    ? refs.map(r => citeItemHtml(r)).join('')
    : '<div class="cite-empty-col">No references found in OpenCitations.</div>';
  const citList = cits.length
    ? cits.map(c => citeItemHtml(c)).join('')
    : '<div class="cite-empty-col">No citing papers found yet.</div>';

  body.innerHTML = `
    ${graphSvg}
    <div class="cite-columns">
      <div>
        <div class="cite-col-title refs">↓ References
          <span class="cite-col-count">${data.ref_total} total${refs.length < data.ref_total ? ', showing '+refs.length : ''}</span>
        </div>
        ${refList}
      </div>
      <div>
        <div class="cite-col-title cits">↑ Cited by
          <span class="cite-col-count">${data.cit_total} total${cits.length < data.cit_total ? ', showing '+cits.length : ''}</span>
        </div>
        ${citList}
      </div>
    </div>
    <div class="cite-note">${citeSourcesNote(data.cit_sources)}References from OpenCitations · titles resolved via Crossref</div>`;
}

// Names failed or keyless sources, so a short list isn't taken for complete.
function citeSourcesNote(reports) {
  if (!reports || !reports.length) return '';
  const parts = reports.map(r => {
    if (r.status === 'ok')
      return escHtml(r.label) + ' ' + (r.label === 'OpenCitations' ? r.count + ' more' : r.count);
    if (r.status === 'no key')      return escHtml(r.label) + ': no API key set';
    if (r.status === 'not indexed') return escHtml(r.label) + ': does not have this paper';
    return `<span class="cite-note-failed">${escHtml(r.label)} failed: ${escHtml(r.error || '')}</span>`;
  });
  return 'Cited by, from ' + parts.join(' · ') + '<br>';
}

function citeItemHtml(item) {
  const meta = [];
  if (item.authors) meta.push(escHtml(item.authors));
  if (item.year)    meta.push(item.year);
  if (item.journal) meta.push(escHtml(item.journal));
  const doiLink = item.doi
    ? `<a href="https://doi.org/${encodeURIComponent(item.doi)}" target="_blank">DOI ${ico('external')}</a>` : '';
  return `<div class="cite-item">
    <div class="cite-item-title">${escHtml(item.title || '(untitled)')}</div>
    <div class="cite-item-meta">${meta.join(' · ')} ${doiLink}${item.found_in && item.found_in.length
      ? ` <span class="cite-found-in">${escHtml(item.found_in.join(', '))}</span>` : ''}</div>
  </div>`;
}

function buildCiteGraph(article, refs, cits) {
  const narrow = typeof window !== 'undefined' && window.matchMedia &&
                 window.matchMedia('(max-width: 700px)').matches;
  const W = narrow ? 380 : 860, H = narrow ? 400 : 320;
  const cx = W/2, cy = narrow ? (H - 34) / 2 : H/2;
  const fs = narrow ? 11 : 9;                     // in the drawing's units (inline: app.css sets 9px)
  const inner = narrow ? 46 : 140;
  const reach = cx - inner - 22;
  const vSpan = narrow ? H - 120 : 210;
  const maxPer = 8;
  const r = refs.slice(0, maxPer);
  const c = cits.slice(0, maxPer);

  let nodes = '', links = '';

  function place(items, side) {
    const n = items.length;
    if (!n) return;
    const dir = (side === 'left' ? -1 : 1);
    items.forEach((it, i) => {
      const x = cx + dir * (inner + reach * (0.35 + 0.65 * (i % 2)));
      const frac = n === 1 ? 0.5 : i / (n - 1);
      const y = cy - vSpan/2 + frac * vSpan;
      const cls = side === 'left' ? 'cite-node-ref' : 'cite-node-cit';
      links += `<line class="cite-link" x1="${cx}" y1="${cy}" x2="${x}" y2="${y}"/>`;
      nodes += `<circle class="${cls}" cx="${x}" cy="${y}" r="8"/>`;
      if (it.year) nodes += `<text class="cite-node-label" x="${x}" y="${y - 13}" text-anchor="middle" style="font-size:${fs}px">${escHtml(String(it.year))}</text>`;
    });
  }
  place(r, 'left');
  place(c, 'right');

  nodes += `<circle class="cite-node-center" cx="${cx}" cy="${cy}" r="12"/>`;
  const shortTitle = (article.title || '').slice(0, 34) + ((article.title||'').length>34?'…':'');
  nodes += `<text class="cite-node-label" x="${cx}" y="${narrow ? H - 8 : cy + 30}" text-anchor="middle" style="font-size:${fs}px;font-weight:700">${escHtml(shortTitle)}</text>`;
  const hx = inner + reach * 0.675;
  nodes += `<text class="cite-axis-label" x="${cx - hx}" y="16" text-anchor="middle">↓ REFERENCES</text>`;
  nodes += `<text class="cite-axis-label" x="${cx + hx}" y="16" text-anchor="middle">↑ CITED BY</text>`;

  return `<div class="cite-graph-wrap">
    <svg class="cite-graph-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet">
      ${links}${nodes}
    </svg>
    <div class="cite-legend">
      <span class="cite-legend-item"><span class="cite-dot center"></span> This paper</span>
      <span class="cite-legend-item"><span class="cite-dot ref"></span> References (what it cites)</span>
      <span class="cite-legend-item"><span class="cite-dot cit"></span> Cited by (what cites it)</span>
    </div>
  </div>`;
}

// ── Export ──
// With result filters on, only the visible cards.
function exportSelection() {
  const all = allArticles.filter(Boolean);
  const cards = [...document.querySelectorAll('.article-card')];
  const visible = cards.filter(c => !c.hidden)
                       .map(c => parseInt((c.id || '').replace('card_', ''), 10))
                       .filter(i => !isNaN(i));
  const filtered = cards.length && visible.length < cards.length;
  return {indices: filtered ? visible : null, count: filtered ? visible.length : all.length,
          total: all.length, filtered};
}

function openExport() {
  if (!allArticles.length) { fail('No articles to export.'); return; }
  const sel = exportSelection();
  if (!sel.count) { fail('The filters hide every result. Change them to export something.', 'Nothing to export'); return; }
  document.getElementById('exportScope').textContent = sel.filtered
    ? `Exports the ${sel.count} of ${sel.total} results your filters show.`
    : (sel.total === 1 ? 'Exports the 1 result.' : `Exports all ${sel.total} results.`);
  document.getElementById('exportSuccess').style.display = 'none';
  openOverlay('exportOverlay');
  if (document.getElementById('zoteroRow')) checkZoteroAvailable();   // not on iOS: no connector there
}
function closeExport() {
  closeOverlay('exportOverlay');
}

function checkZoteroAvailable() {
  const row    = document.getElementById('zoteroRow');
  const status = document.getElementById('zoteroStatus');
  const btn    = document.getElementById('zoteroSendBtn');
  status.textContent = 'Checking for Zotero…';
  btn.disabled = true;
  fetch('/export/zotero/check')
    .then(r => r.json())
    .then(d => {
      if (d.available) {
        row.classList.remove('unavailable');
        status.textContent = d.via === 'web'
          ? 'Adds all results to your online Zotero library, which your Zotero apps sync.'
          : 'Adds all results straight into your Zotero library.';
        btn.disabled = false;
      } else {
        row.classList.add('unavailable');
        status.textContent = MS.onIOS
          ? 'Add a Zotero API key in Settings to save results to your Zotero library.'
          : 'Zotero isn\'t running. Open the Zotero desktop app, or add a Zotero API key in Settings.';
        btn.disabled = true;
      }
    })
    .catch(() => {
      row.classList.add('unavailable');
      status.textContent = 'Couldn\'t check Zotero status.';
      btn.disabled = true;
    });
}

async function sendToZotero() {
  const btn = document.getElementById('zoteroSendBtn');
  const status = document.getElementById('zoteroStatus');
  btn.disabled = true;
  btn.textContent = 'Sending…';
  try {
    const res  = await fetch('/export/zotero', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({indices: exportSelection().indices})
    });
    const data = await res.json();
    if (data.ok) {
      status.innerHTML = '✓ ' + escHtml(data.message);
      btn.textContent = 'Sent ✓';
      showToast('Sent to Zotero!', 'green');
      setTimeout(() => { btn.textContent = 'Send to Zotero'; btn.disabled = false; }, 2500);
    } else {
      status.innerHTML = '<svg class="ico" aria-hidden="true"><use href="#i-warning"/></svg> ' + escHtml(data.message);
      btn.textContent = 'Send to Zotero';
      btn.disabled = false;
      fail(data.message);
    }
  } catch(e) {
    btn.textContent = 'Send to Zotero';
    btn.disabled = false;
    fail('Zotero send failed: ' + e.message);
  }
}

async function askForZoteroKey(message) {
  const yes = await ask({title: 'Save to Zotero', text: message, okLabel: 'Open Settings'});
  if (!yes) return;
  await openSettings();
  const field = document.getElementById('set_zotero');
  if (field) setTimeout(() => { field.scrollIntoView({block: 'center'}); field.focus(); }, 300);
}

async function sendSingleToZotero(idx, ev) {
  const btn = ev && ev.currentTarget ? ev.currentTarget : null;
  if (btn) { btn.disabled = true; btn.innerHTML = `${ico('download')} Sending…`; }
  try {
    const res = await fetch('/export/zotero/single', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({idx})
    });
    const data = await res.json();
    if (data.ok) {
      if (btn) btn.innerHTML = `${ico('download')} Sent`;
      showToast(data.message || 'Sent to Zotero!', 'green');
      if (btn) setTimeout(() => { btn.innerHTML = `${ico('download')} Zotero`; btn.disabled = false; }, 2500);
    } else {
      if (btn) { btn.innerHTML = `${ico('download')} Zotero`; btn.disabled = false; }
      if (data.need_key) { askForZoteroKey(data.message); return; }
      fail(data.message || 'Could not send to Zotero.');
    }
  } catch(e) {
    if (btn) { btn.innerHTML = `${ico('download')} Zotero`; btn.disabled = false; }
    fail('Zotero send failed: ' + e.message);
  }
}

// iOS picks the folder once, in the system's picker; returns its name, or '' for none.
async function pickExportFolder() {
  const native = globalThis.__msNative;
  if (!native || !native.pickFolder) return '';
  const got = await native.pickFolder();
  if (!got) return '';
  const name = typeof got === 'string' ? got : 'the folder you picked';
  const text = document.getElementById('exportsFolderText');
  const btn = document.getElementById('exportsFolderBtn');
  if (text) { text.textContent = 'Saving to '; text.append(Object.assign(document.createElement('b'), {textContent: name}), ', picked in Files.'); }
  if (btn) btn.textContent = 'Change folder…';
  return name;
}

async function doExport(retried) {
  const fmt = document.querySelector('input[name=exportFmt]:checked').value;
  let data;
  try {
    const res = await fetch('/export', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({format: fmt, indices: exportSelection().indices})
    });
    data = await res.json();
  } catch (e) { fail('MedSearch did not answer: ' + e.message, "Couldn't export"); return; }
  if (data.need_folder && !retried) {
    if (await pickExportFolder()) return doExport(true);
    fail('Pick a folder, such as Downloads, for MedSearch to save exports in.', 'Nothing exported');
    return;
  }
  if (data.error || !data.paths) { fail(data.error || 'The export did not finish.', "Couldn't export"); return; }
  const succ = document.getElementById('exportSuccess');
  succ.style.display = 'block';
  succ.textContent = `✓ Saved in ${data.folder}: ${(data.names || data.paths).join(', ')}`;
  if (data.can_show) {
    const show = document.createElement('button');
    show.type = 'button';
    show.className = 'btn-secondary export-show-btn';
    show.textContent = MS.onWindows ? 'Show in Explorer' : 'Show in Finder';
    show.onclick = () => fetch('/exports/show', {method: 'POST'}).then(r => r.json())
      .then(d => { if (!d.ok) fail(d.message, "Couldn't show the exports"); })
      .catch(e => fail(e.message, "Couldn't show the exports"));
    succ.appendChild(document.createTextNode(' '));
    succ.appendChild(show);
  }
  showToast('Export complete!', 'green');
}

// ── Settings ──
// Libraries and provider change live, so leaving without saving puts them back.
let _settingsSaved = false, _librariesBefore = null, _providerBefore = null;
async function openSettings() {
  _settingsSaved = false;
  _librariesBefore = {list: JSON.parse(JSON.stringify(institutionProxies)), active: activeProxy};
  _providerBefore = aiProvider;
  openOverlay('settingsOverlay');
  const fields = {
    anthropic_api_key: 'set_anthropic',
    openrouter_api_key: 'set_openrouter',
    pubmed_api_key:    'set_pubmed',
    scopus_api_key:    'set_scopus',
    scopus_insttoken:  'set_scopus_insttoken',
    wos_api_key:       'set_wos',
    ieee_api_key:      'set_ieee',
    semantic_scholar_api_key: 'set_semanticscholar',
    google_books_api_key: 'set_googlebooks',
    zotero_api_key:    'set_zotero',
    openalex_api_key:  'set_openalex',
    core_api_key:      'set_core',
    unpaywall_email:   'set_email',
  };
  _keysToClear.clear();
  document.querySelectorAll('.key-remove').forEach(b => b.remove());
  for (const id of Object.values(fields)) {
    const el = document.getElementById(id);
    if (el) {
      el.disabled = false;
      el.value = '';
      el.classList.remove('has-saved');
      if (el.dataset.origPlaceholder) el.placeholder = el.dataset.origPlaceholder;
      else el.dataset.origPlaceholder = el.placeholder;
    }
  }
  try {
    const res  = await fetch('/settings');
    const data = await res.json();
    document.getElementById('loginField').hidden = !data.can_open_at_login;
    loadCommandLine();
    document.getElementById('set_open_at_login').checked = !!data.open_at_login;
    for (const [key, id] of Object.entries(fields)) {
      const el  = document.getElementById(id);
      const val = data[key];
      if (!el || !val) continue;
      if (key === 'unpaywall_email') {
        el.value = val;
        el.classList.add('has-saved');
      } else {
        // API keys stay masked: only the last 4 characters show.
        const last4 = val.slice(-4);
        el.placeholder = `✓ Saved (••••${last4}) — type to replace`;
        el.classList.add('has-saved');
        _addRemoveKeyButton(el, key);
      }
    }
  } catch(e) { }
  // Merged, so the predefined ones always show and saved URLs land in their slots.
  try {
    const s = await (await fetch('/settings')).json();
    if (Array.isArray(s.institution_proxies)) savedProxies = s.institution_proxies;
    if (typeof s.active_proxy === 'number') activeProxy = s.active_proxy;
    institutionProxies = buildInstitutions();
    if (s.library_resources) libraryResources = s.library_resources;
    if (AI_PROVIDERS[s.ai_provider]) { aiProvider = s.ai_provider; renderAiProvider(); }
    const mainModel = document.getElementById('set_openrouter_main');
    const fastModel = document.getElementById('set_openrouter_fast');
    if (mainModel) mainModel.value = s.openrouter_model_main || '';
    if (fastModel) fastModel.value = s.openrouter_model_fast || '';
    localModel = s.local_ai_model || '';
    localRuns = s.local_ai_runs === 'server' ? 'server' : 'medsearch';
    builtinModel = s.local_builtin_model || '';
    renderAiProvider();
    document.getElementById('set_local_url').value = s.local_ai_url || '';
    document.getElementById('set_local_model').innerHTML =
      localModel ? `<option value="${escHtml(localModel)}">${escHtml(localModel)}</option>` : '';
    if (aiProvider === 'local') _loadLocal();
  } catch(e) {}
  renderProxyRows();
  resourceDraft = {on: [...(libraryResources.on || [])],
                   own: (libraryResources.own || []).map(r => ({...r}))};
  document.getElementById('resourceName').value = document.getElementById('resourceUrl').value = '';
  renderResourceList();
}
// A blank field keeps the saved key, so removing one is its own action, applied on Save.
const _keysToClear = new Set();
function _addRemoveKeyButton(input, key) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'key-remove';
  btn.textContent = 'Remove';
  btn.onclick = () => {
    const removing = !_keysToClear.has(key);
    if (removing) _keysToClear.add(key); else _keysToClear.delete(key);
    input.value = '';
    input.disabled = removing;
    input.placeholder = removing ? 'Will be removed when you save'
                                 : input.dataset.savedPlaceholder;
    btn.textContent = removing ? 'Keep' : 'Remove';
  };
  input.dataset.savedPlaceholder = input.placeholder;
  input.insertAdjacentElement('afterend', btn);
}

function closeSettings() {
  if (!_settingsSaved && _librariesBefore) {
    institutionProxies = _librariesBefore.list;
    activeProxy = _librariesBefore.active;
    renderProxyPicker();
  }
  if (!_settingsSaved && _providerBefore) {
    aiProvider = _providerBefore;
    renderAiProvider();
  }
  _librariesBefore = null;
  _providerBefore = null;
  _settingsSaved = false;
  closeOverlay('settingsOverlay');
}

// ── Institutional proxy management ──
function renderProxyRows() {
  const wrap = document.getElementById('proxyList');
  if (!wrap) return;
  wrap.innerHTML = institutionProxies.map((p, i) => {
    const hasUrl = !!(p.url && p.url.trim());
    const status = hasUrl
      ? `<span class="proxy-status set">✓ ready</span>`
      : `<span class="proxy-status unset">needs setup</span>`;
    const delBtn = p.predefined ? ''
      : `<button class="proxy-del" onclick="deleteCustomInstitution(${i})" title="Remove">✕</button>`;
    return `
      <div class="proxy-row ${i === activeProxy ? 'active' : ''}">
        <input type="radio" name="proxyActive" class="proxy-active" ${i === activeProxy ? 'checked' : ''}
               ${hasUrl ? '' : 'disabled'} onchange="pickActiveInSettings(${i})"
               title="${hasUrl ? 'Use this institution' : 'Add a proxy URL first'}">
        <span class="proxy-name">${escHtml(p.label)}</span>
        ${status}
        <button class="proxy-edit" onclick="openProxyEditor(${i})">${hasUrl ? 'Edit' : 'Set up'}</button>
        ${delBtn}
        ${hasUrl ? `<div class="proxy-remember">
          <label class="settings-check"><input type="checkbox" ${p.remember ? 'checked' : ''}
                 onchange="institutionProxies[${i}].remember = this.checked"> Remember sign-in</label>
          <div class="settings-hint">Kept in ${MS.onWindows ? 'Windows Credential Manager' : 'your Keychain'}; filled only on ${escHtml(signinDomain(p.url))}</div>
        </div>` : ''}
      </div>`;
  }).join('');
}

function pickActiveInSettings(i) {
  activeProxy = i;
  renderProxyRows();
}

function deleteCustomInstitution(i) {
  institutionProxies.splice(i, 1);
  if (i < activeProxy) activeProxy--;
  else if (i === activeProxy) activeProxy = -1;
  renderProxyRows();
  renderProxyPicker();
}

// ── Add/edit institution popup ──
let editingProxyIndex = null;

function openProxyEditor(i) {
  editingProxyIndex = (typeof i === 'number') ? i : null;
  const isEdit = editingProxyIndex !== null;
  const inst = isEdit ? institutionProxies[editingProxyIndex] : null;
  document.getElementById('proxyEditorTitle').textContent =
    isEdit ? `Set up ${inst.label}` : 'Add an institution';
  const labelField = document.getElementById('proxyEditorLabelField');
  const labelInput = document.getElementById('proxyEditorLabel');
  if (isEdit && inst.predefined) {
    labelField.style.display = 'none';
  } else {
    labelField.style.display = '';
    labelInput.value = isEdit ? (inst.label || '') : '';
  }
  document.getElementById('proxyEditorUrl').value = isEdit ? (inst.url || '') : '';
  document.getElementById('proxyEditorOpenUrl').value = isEdit ? (inst.openurl || '') : '';
  openOverlay('proxyEditorOverlay');
  setTimeout(() => document.getElementById('proxyEditorUrl').focus(), 50);
}

function closeProxyEditor() {
  closeOverlay('proxyEditorOverlay');
  editingProxyIndex = null;
}

function saveProxyEditor() {
  const url = document.getElementById('proxyEditorUrl').value.trim();
  const openurl = document.getElementById('proxyEditorOpenUrl').value.trim();
  const labelInput = document.getElementById('proxyEditorLabel');
  if (editingProxyIndex !== null) {
    institutionProxies[editingProxyIndex].url = url;
    institutionProxies[editingProxyIndex].openurl = openurl;
    if (!institutionProxies[editingProxyIndex].predefined) {
      institutionProxies[editingProxyIndex].label = labelInput.value.trim() || 'Institution';
    }
    if (url && activeProxy === -1) activeProxy = editingProxyIndex;
  } else {
    if (!url) { closeProxyEditor(); return; }
    institutionProxies.push({id: null, label: labelInput.value.trim() || 'Institution', url: url,
                             openurl: openurl, predefined: false});
    if (activeProxy === -1) activeProxy = institutionProxies.length - 1;
  }
  closeProxyEditor();
  renderProxyRows();
  renderProxyPicker();
}

function renderProxyPicker() {
  const sel = document.getElementById('proxyPicker');
  if (!sel) return;
  // The option value is the merged-list index, which sets the right active proxy.
  const usable = institutionProxies
    .map((p, i) => ({p, i}))
    .filter(x => x.p.url && x.p.url.trim());
  const rowLabel = document.getElementById('proxyRowLabel');
  if (!usable.length) {
    sel.style.display = 'none';
    if (rowLabel) rowLabel.hidden = true;
    return;
  }
  sel.style.display = '';
  if (rowLabel) rowLabel.hidden = false;
  const opts = usable.map(({p, i}) =>
    `<option value="${i}" ${i === activeProxy ? 'selected' : ''}>${escHtml(p.label || 'Library')}</option>`
  ).join('');
  sel.innerHTML = opts + `<option value="-1" ${activeProxy === -1 ? 'selected' : ''}>No library</option>`;
}

function onProxyPick(val) {
  activeProxy = parseInt(val, 10);
  fetch('/proxy/active', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({index: activeProxy})
  }).catch(() => {});
  rerenderVisibleCards();
}

function rerenderVisibleCards() {
  document.querySelectorAll('.article-card').forEach(card => {
    const idx = parseInt((card.id || '').replace('card_', ''), 10);
    const a = allArticles[idx];
    if (!a) return;
    const fresh = makeCard(a);
    fresh.id = card.id;
    card.replaceWith(fresh);
  });
  applyResultFilters();
}

// A predefined library's only when it differs (an emptied one included), so the
// built-in one can be corrected later.
function openUrlToSave(p) {
  const openurl = (p.openurl || '').trim();
  const preset = PREDEFINED_INSTITUTIONS.find(x => p.id && x.id === p.id);
  if (preset) return openurl === preset.openurl ? {} : {openurl};
  return openurl ? {openurl} : {};
}

async function saveSettings() {
  const raw = {
    anthropic_api_key: document.getElementById('set_anthropic').value.trim(),
    openrouter_api_key: document.getElementById('set_openrouter').value.trim(),
    pubmed_api_key:    document.getElementById('set_pubmed').value.trim(),
    scopus_api_key:    document.getElementById('set_scopus').value.trim(),
    scopus_insttoken:  document.getElementById('set_scopus_insttoken').value.trim(),
    wos_api_key:       document.getElementById('set_wos').value.trim(),
    ieee_api_key:      document.getElementById('set_ieee').value.trim(),
    semantic_scholar_api_key: document.getElementById('set_semanticscholar').value.trim(),
    google_books_api_key: document.getElementById('set_googlebooks').value.trim(),
    zotero_api_key:    document.getElementById('set_zotero').value.trim(),
    openalex_api_key:  document.getElementById('set_openalex').value.trim(),
    core_api_key:      document.getElementById('set_core').value.trim(),
    unpaywall_email:   document.getElementById('set_email').value.trim(),
  };
  // Blank fields are left out: sending them would wipe saved keys.
  const payload = {};
  for (const [k, v] of Object.entries(raw)) {
    if (v && !_keysToClear.has(k)) payload[k] = v;
  }
  payload.clear = [..._keysToClear];
  payload.ai_provider = aiProvider;
  const orMain = document.getElementById('set_openrouter_main');
  const orFast = document.getElementById('set_openrouter_fast');
  if (orMain && orMain.value.trim()) payload.openrouter_model_main = orMain.value.trim();
  if (orFast && orFast.value.trim()) payload.openrouter_model_fast = orFast.value.trim();
  if (aiProvider === 'local') {
    payload.local_ai_runs = localRuns;
    if (builtinModel) payload.local_builtin_model = builtinModel;
    // A hidden address isn't checked: an old one can't stop a save.
    if (localRuns === 'server' || !builtin.available) {
      payload.local_ai_url = document.getElementById('set_local_url').value.trim();
      payload.local_ai_model = document.getElementById('set_local_model').value || localModel;
    }
  }
  // The id is kept, so a predefined URL returns to its slot and isn't duplicated as custom.
  const cleanProxies = institutionProxies
    .filter(p => (p.url || '').trim())
    .map(p => ({
      ...(p.id ? {id: p.id} : {}),
      label: (p.label || '').trim() || 'Institution',
      url: (p.url || '').trim(),
      ...openUrlToSave(p),
      ...(p.remember ? {remember_signin: true} : {}),
    }));
  payload.institution_proxies = cleanProxies;
  payload.active_proxy = activeProxy;
  // A resource typed but not added is added now, or nothing saves.
  if (resourceDraft) {
    if (!addOwnResource()) return;
    payload.library_resources = resourceDraft;
  }
  if (!document.getElementById('loginField').hidden)
    payload.open_at_login = document.getElementById('set_open_at_login').checked;

  const saved = await (await fetch('/settings', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify(payload)
  })).json().catch(() => ({ok: false, message: 'MedSearch did not answer.'}));
  if (!saved.ok) { fail(saved.message || 'Settings could not be saved.', "Couldn't save settings"); return; }
  // A warning means the settings are saved, except one part.
  if (saved.warning) fail(saved.warning, 'Opening at login was not changed');
  savedProxies = cleanProxies;
  institutionProxies = buildInstitutions();
  renderProxyPicker();
  if (payload.library_resources) {
    libraryResources = payload.library_resources;
    renderResourceButtons();
  }
  try {
    const s = await (await fetch('/settings')).json();
    refreshDbKeyBadges(s);
    if (typeof s.has_ai_key === 'boolean') {
      aiHasKey = s.has_ai_key;
      aiEnabled = s.has_ai_key && s.ai_enabled !== false;
      applyAIState();
    }
    // The key that counts is the one of the provider in use.
    if (AI_PROVIDERS[s.ai_provider]) { aiProvider = s.ai_provider; renderAiProvider(); }
  } catch(e) {}
  _settingsSaved = true;
  closeSettings();
  showToast('Settings saved.', 'green');
}

// ── History ──
function reuseQuery(q) {
  document.getElementById('searchInput').value = q;
  runSearch();
}
function updateHistory(q) {
  const list = document.getElementById('historyList');
  [...list.querySelectorAll('.history-item')].forEach(i => { if (i.dataset.query === q) i.remove(); });
  const item = document.createElement('div');
  item.className = 'history-item';
  item.dataset.query = q;
  item.innerHTML =
    `<span class="history-text" onclick="reuseQuery(this.parentNode.dataset.query)">${escHtml(q)}</span>
     <button class="history-delete" onclick="deleteRecent(this.parentNode.dataset.query, event)" title="Remove">✕</button>`;
  list.prepend(item);
}

// ── Three-dots menus ──
function toggleDotsMenu(id, event) {
  event.stopPropagation();
  const menu = document.getElementById(id);
  const isOpen = menu.classList.contains('open');
  document.querySelectorAll('.dots-menu').forEach(m => m.classList.remove('open'));
  if (!isOpen) menu.classList.add('open');
}
document.addEventListener('click', () => {
  document.querySelectorAll('.dots-menu').forEach(m => m.classList.remove('open'));
  document.querySelectorAll('.scihub-alts.open').forEach(m => m.classList.remove('open'));
});

// ── Sci-Hub mirrors ──
async function toggleScihubAlts(event, idx) {
  event.stopPropagation();
  event.preventDefault();
  const menu = document.getElementById('scihub_alts_' + idx);
  if (!menu) return;
  // iOS: the system's action sheet; undefined means it could not show.
  const native = globalThis.__msNative;
  if (native && native.choose) {
    const items = [...menu.querySelectorAll('.scihub-alt-item')];
    const r = event.currentTarget ? event.currentTarget.getBoundingClientRect() : null;
    const i = await native.choose('Other Sci-Hub mirrors', "If this one doesn't work, try:",
                                  items.map(b => b.textContent),
                                  r && {x: r.left, y: r.top, w: r.width, h: r.height});
    if (i !== undefined) { if (i !== null && items[i]) items[i].click(); return; }
  }
  const wasOpen = menu.classList.contains('open');
  document.querySelectorAll('.scihub-alts.open').forEach(m => m.classList.remove('open'));
  if (!wasOpen) menu.classList.add('open');
}

// ── Clearing recent and saved searches ──
function deleteRecent(q, event) {
  event.stopPropagation();
  const list = document.getElementById('historyList');
  [...list.querySelectorAll('.history-item')].forEach(i => {
    if (i.dataset.query === q) i.remove();
  });
  fetch('/history/delete', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({query: q})
  });
}

function clearAllRecent() {
  document.querySelectorAll('.dots-menu').forEach(m => m.classList.remove('open'));
  document.getElementById('historyList').innerHTML = '';
  fetch('/history/clear', {method: 'POST'});
  showToast('Recent searches cleared', '');
}

async function clearAllSaved() {
  document.querySelectorAll('.dots-menu').forEach(m => m.classList.remove('open'));
  const yes = await ask({title: 'Remove all saved searches?', text: 'This cannot be undone.',
                        okLabel: 'Remove all', danger: true});
  if (!yes) return;
  const res  = await fetch('/saved/clear', {method: 'POST'});
  const data = await res.json();
  renderSaved(data.saved || []);
  showToast('All saved searches removed', '');
}

// ── Saved searches ──
async function saveCurrentSearch() {
  if (!lastSearchParams) { fail('Run a search first.'); return; }
  const said = describeSearch(lastSearchParams);
  const name = await ask({title: 'Name this saved search', input: said, okLabel: 'Save'});
  if (name === null) return;
  const payload = {...lastSearchParams, name: name.trim() || said};
  const res  = await fetch('/saved', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify(payload)
  });
  const data = await res.json();
  renderSaved(data.saved);
  showToast('Search saved.', 'green');
}

function renderSaved(items) {
  const list = document.getElementById('savedList');
  if (!items || !items.length) {
    list.innerHTML = '<div class="saved-empty">No saved searches yet</div>';
    return;
  }
  list.innerHTML = items.map(s => `
    <div class="saved-item" data-id="${s.id}">
      <div class="saved-item-main" onclick='runSaved(${JSON.stringify(s).replace(/&/g,"&amp;").replace(/'/g,"&#39;")})'>
        <div class="saved-name">${escHtml(s.name)}</div>
        <div class="saved-sub">${escHtml(describeSearch(s))}</div>
      </div>
      <button class="saved-delete" onclick="deleteSaved('${s.id}', event)" title="Delete">✕</button>
    </div>`).join('');
}

function runSaved(s) {
  document.getElementById('searchInput').value = s.query;
  document.getElementById('maxResults').value  = s.max_results || 10;
  document.getElementById('yearFrom').value    = s.year_from || '';
  document.getElementById('yearTo').value      = s.year_to   || '';
  document.getElementById('strictToggle').checked = (s.strict !== false);
  setPerson('author', s.author || null);
  setPerson('institution', s.institution || null);
  setSortMode(s.sort === 'date' ? 'date' : 'relevance', true);
  updateQueryHint();

  document.querySelectorAll('.db-item').forEach(item => {
    const on = (s.sources || []).includes(item.dataset.db);
    item.classList.toggle('checked', on);
  });

  runSearch();
}

async function deleteSaved(id, event) {
  event.stopPropagation();   // don't trigger runSaved
  const res  = await fetch('/saved/' + id, {method: 'DELETE'});
  const data = await res.json();
  renderSaved(data.saved);
  showToast('Saved search removed', '');
}

// ── MeSH ──
function useMesh(term) {
  document.getElementById('searchInput').value = term;
  updateQueryHint();
  showToast('Search box updated. Press Search to run it.', '');
}

// ── Helpers ──
// Markdown is rendered after escaping, so AI text can never inject markup.
function renderMd(src) {
  const inline = t => t
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[\s(])\*([^*\s][^*]*)\*(?=[\s).,;:!?]|$)/g, '$1<em>$2</em>');
  const out = [];
  let list = null, para = [], fence = null;
  const flushPara = () => { if (para.length) { out.push('<p>' + inline(para.join(' ')) + '</p>'); para = []; } };
  const flushList = () => { if (list) { out.push(`<${list.tag}>` + list.items.map(i => '<li>' + inline(i) + '</li>').join('') + `</${list.tag}>`); list = null; } };
  const flushFence = () => { out.push('<pre><code>' + fence.join('\n') + '</code></pre>'); fence = null; };
  for (const raw of escHtml(src || '').split('\n')) {
    const line = raw.trimEnd();
    let m;
    if (/^\s*```/.test(line)) {
      if (fence) flushFence(); else { flushPara(); flushList(); fence = []; }
      continue;
    }
    if (fence) { fence.push(raw); continue; }
    if (!line.trim()) { flushPara(); flushList(); continue; }
    if ((m = line.match(/^\s*(#{1,4})\s+(.*)$/))) {
      flushPara(); flushList();
      out.push(`<div class="md-h md-h${m[1].length}">` + inline(m[2]) + '</div>');
    } else if ((m = line.match(/^\s*[-*•]\s+(.*)$/)) || (m = line.match(/^\s*(\d+)[.)]\s+(.*)$/))) {
      flushPara();
      const tag = /^\s*\d/.test(line) ? 'ol' : 'ul';
      if (!list || list.tag !== tag) { flushList(); list = {tag, items: []}; }
      list.items.push(m[m.length - 1]);
    } else if (/^\s*(---+|\*\*\*+)\s*$/.test(line)) {
      flushPara(); flushList(); out.push('<hr>');
    } else {
      flushList(); para.push(line.trim());
    }
  }
  flushPara(); flushList();
  if (fence) flushFence();
  return out.join('');
}
function setMd(el, text) { el._raw = text; el.innerHTML = renderMd(text); }

function ico(name) { return `<svg class="ico" aria-hidden="true"><use href="#i-${name}"/></svg>`; }

function setStatus(state, text) {
  const dot = document.getElementById('statusDot');
  dot.className = 'status-dot ' + (state === 'idle' ? '' : state);
  document.getElementById('statusText').textContent = text;
}

// ── Overlays ──
const _reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
const _EASE = 'cubic-bezier(0.2, 0, 0, 1)';
function _panelOf(overlay) { return overlay.firstElementChild; }

// On a phone under the native chrome screens slide. Transform only: a scale
// re-blurs the page behind on every frame.
const _sheetsSlide = () => document.documentElement.classList.contains('native-chrome') &&
                           window.matchMedia('(max-width: 700px)').matches;
// On an iPad touch.css centres by a transform an animation would replace: these fade instead.
const _sheetsCentred = () => document.documentElement.classList.contains('native-chrome') &&
                             !window.matchMedia('(max-width: 700px)').matches;
const _SHEET_EASE = 'cubic-bezier(0.32, 0.72, 0, 1)';
// Quickens as it leaves: the X and the bars wait for it.
const _SHEET_OUT_EASE = 'cubic-bezier(0.4, 0, 1, 1)';
const _SHEET_IN = 480, _SHEET_OUT = 240;
// .sliding drops the scroll-edge mask (touch.css), whose clear band shows the page through mid-slide.
function _sliding(el, a) {
  el.classList.add('sliding');
  const done = () => el.classList.remove('sliding');
  a.addEventListener('finish', done);
  a.addEventListener('cancel', done);
  return a;
}
function _sheetIn(el) {
  el.classList.remove('closing');
  if (_reduceMotion.matches || !el.animate) return null;
  if (_sheetsSlide()) return _sliding(el, el.animate([{transform: 'translateY(100%)'}, {transform: 'none'}],
                                                     {duration: _SHEET_IN, easing: _SHEET_EASE}));
  if (_sheetsCentred()) return el.animate([{opacity: 0}, {opacity: 1}], {duration: 220, easing: _EASE});
  return el.animate([{opacity: 0, transform: 'translateY(8px) scale(0.985)'},
                     {opacity: 1, transform: 'none'}], {duration: 220, easing: _EASE});
}
function _sheetOut(el) {
  if (_reduceMotion.matches || !el.animate) return null;
  const a = _sheetsSlide()
    ? _sliding(el, el.animate([{transform: 'none'}, {transform: 'translateY(100%)'}],
                              {duration: _SHEET_OUT, easing: _SHEET_OUT_EASE}))
    : _sheetsCentred() ? el.animate([{opacity: 1}, {opacity: 0}], {duration: 160, easing: _EASE})
    : el.animate([{opacity: 1, transform: 'none'},
                  {opacity: 0, transform: 'translateY(8px) scale(0.985)'}], {duration: 160, easing: _EASE});
  // .closing: the iOS chrome counts it gone at once. It stays until _sheetIn reopens it: taken off
  // sooner, the sheet briefly counts as open and the bars flicker.
  el.classList.add('closing');
  a.addEventListener('cancel', () => el.classList.remove('closing'));
  return a;
}

function openOverlay(id) {
  const ov = document.getElementById(id);
  if (!ov) return;
  if (ov.classList.contains('open') && !ov._closing) return;
  const panel = _panelOf(ov);
  if (ov._closing) {               // still sliding out: turn it round
    ov._closing = false;
    ov.getAnimations().forEach(a => a.cancel());
    if (panel) panel.getAnimations().forEach(a => a.cancel());
  }
  ov.classList.add('open');
  if (panel) panel.classList.remove('closing');
  if (_reduceMotion.matches || !panel || !panel.animate) return;
  ov.animate([{opacity: 0}, {opacity: 1}], {duration: _sheetsSlide() ? 250 : 180, easing: 'linear'});
  _sheetIn(panel);
}

function closeOverlay(id) {
  const ov = document.getElementById(id);
  if (!ov || !ov.classList.contains('open') || ov._closing) return;
  const panel = _panelOf(ov);
  if (_reduceMotion.matches || !panel || !panel.animate) { ov.classList.remove('open'); return; }
  ov._closing = true;
  ov.animate([{opacity: 1}, {opacity: 0}], {duration: _sheetsSlide() ? _SHEET_OUT : 160, easing: 'linear'});
  _sheetOut(panel).onfinish = () => {
    if (!ov._closing) return;
    ov._closing = false;
    ov.classList.remove('open');
  };
}

// ── Dock panels ──
function _openPanel() { return document.querySelector('.dock-panel:not([hidden])'); }

function togglePanel(id, trigger) {
  const panel = document.getElementById(id);
  const wasOpen = !panel.hidden && !panel._closing;
  closePanels(true);
  if (wasOpen) return;
  const fromTop = !!trigger.closest('.topbar');
  panel.classList.toggle('from-top', fromTop);
  panel.classList.toggle('from-bottom', !fromTop);
  panel.hidden = false;
  panel.classList.remove('closing');
  const r = trigger.getBoundingClientRect();
  const w = panel.offsetWidth;
  const left = Math.max(12, Math.min(window.innerWidth - w - 12, r.left + r.width / 2 - w / 2));
  panel.style.left = left + 'px';
  panel.style.transformOrigin = `${r.left + r.width / 2 - left}px ${fromTop ? '0%' : '100%'}`;
  panel._trigger = trigger;
  trigger.classList.add('on');
  trigger.setAttribute('aria-expanded', 'true');
  if (!_reduceMotion.matches && panel.animate) {
    if (_sheetsSlide() || _sheetsCentred()) _sheetIn(panel);
    else panel.animate([{opacity: 0, transform: 'scale(0.96)'}, {opacity: 1, transform: 'none'}],
                       {duration: 200, easing: _EASE});
  }
  if (id === 'panelAI') { loadUsage(); return; }
  const first = panel.querySelector('input, select, button, [tabindex]');
  if (first && fromTop === false) setTimeout(() => first.focus({preventScroll: true}), 30);
}

function closePanels(instant) {
  // One panel at a time: one still fading goes at once.
  document.querySelectorAll('.dock-panel').forEach(p => {
    if (p._closing) { p.getAnimations().forEach(a => a.cancel()); p._closing = false; p.hidden = true; }
  });
  const panel = _openPanel();
  if (!panel) return;
  const t = panel._trigger;
  if (t) { t.classList.remove('on'); t.setAttribute('aria-expanded', 'false'); }
  if (instant || _reduceMotion.matches || !panel.animate) { panel.hidden = true; return; }
  const a = (_sheetsSlide() || _sheetsCentred()) ? _sheetOut(panel)
          : panel.animate([{opacity: 1, transform: 'none'}, {opacity: 0, transform: 'scale(0.96)'}],
                          {duration: 150, easing: _EASE});
  panel._closing = true;
  a.onfinish = () => { if (panel._closing) { panel._closing = false; panel.hidden = true; } };
}

document.addEventListener('mousedown', e => {
  const panel = _openPanel();
  if (!panel) return;
  if (panel.contains(e.target) || (panel._trigger && panel._trigger.contains(e.target))) return;
  closePanels();
});

// Top-most only; returns whether it closed anything. statusbar.py asks this before
// hiding the window.
function closeTopDialog() {
  const open = [...document.querySelectorAll('.modal-overlay.open, .pdf-overlay.open')];
  const top = open[open.length - 1];
  if (!top) return false;
  const closers = {failOverlay: closeFail, askOverlay: () => closeAsk(null), explainOverlay: closeExplain, citeOverlay: closeCitations,
                   settingsOverlay: closeSettings, exportOverlay: closeExport,
                   apiKeyPromptOverlay: closeApiKeyPrompt, proxyEditorOverlay: closeProxyEditor,
                   pdfOverlay: closePdf, updateOverlay: closeUpdate,
                   onboardOverlay: closeOnboarding};
  if (!closers[top.id]) return false;
  closers[top.id]();
  return true;
}

document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  const dialogOpen = !!document.querySelector('.modal-overlay.open, .pdf-overlay.open');
  if (_openPanel() && !dialogOpen) { e.preventDefault(); closePanels(); return; }
  if (closeTopDialog()) { e.preventDefault(); return; }
  if (!dialogOpen && synthesisOpen) { e.preventDefault(); closeSynthesis(); }
});

// Resolves to the typed text (with `input`) or true; null when dismissed.
// iOS: window.__msNative (shell.py) shows the system's alert; else the page's own dialog.
let _askResolve = null, _askReturnFocus = null;
function ask(o) {
  const native = globalThis.__msNative;
  if (native && native.ask) return native.ask(o);
  return _pageAsk(o);
}
function _pageAsk(o) {
  document.getElementById('askTitle').textContent = o.title || '';
  document.getElementById('askText').textContent  = o.text || '';
  const field = document.getElementById('askField');
  const input = document.getElementById('askInput');
  const hasInput = o.input !== undefined;
  field.hidden = !hasInput;
  input.value = hasInput ? o.input : '';
  input.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); closeAsk(true); } };
  const ok = document.getElementById('askOk');
  ok.textContent = o.okLabel || 'OK';
  ok.classList.toggle('danger', !!o.danger);
  _askReturnFocus = document.activeElement;
  openOverlay('askOverlay');
  setTimeout(() => { if (hasInput) { input.focus(); input.select(); } else ok.focus(); }, 30);
  return new Promise(res => { _askResolve = res; });
}
function closeAsk(confirmed) {
  const res = _askResolve; _askResolve = null;
  const hasInput = !document.getElementById('askField').hidden;
  closeOverlay('askOverlay');
  if (_askReturnFocus && _askReturnFocus.focus) _askReturnFocus.focus();
  if (res) res(confirmed ? (hasInput ? document.getElementById('askInput').value : true) : null);
}

function showCommandLine(data) {
  const field = document.getElementById('commandField');
  if (!field) return;
  field.hidden = !data.available;
  document.getElementById('set_command_line').checked = !!(data.installed && data.current);
}

async function loadCommandLine() {
  if (!document.getElementById('commandField')) return;
  try {
    showCommandLine(await (await fetch('/command_line')).json());
  } catch (e) { /* the field stays hidden */ }
}

// At once, not on Save: macOS may ask for the password, and the box shows what is there.
async function changeCommandLine(install) {
  const box = document.getElementById('set_command_line');
  box.disabled = true;
  try {
    const res = await fetch('/command_line', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                              body: JSON.stringify({install})});
    const data = await res.json();
    showCommandLine(data);
    if (data.ok) showToast(install ? 'Type medsearch in a new terminal.' : 'The medsearch command is removed.', 'green');
    else fail(data.message || 'It did not work.', "Couldn't change the command line");
  } catch (e) {
    box.checked = !install;
    fail('MedSearch did not answer: ' + e.message, "Couldn't change the command line");
  } finally {
    box.disabled = false;
  }
}

async function uninstallMedSearch() {
  const win = !!MS.onWindows;
  const yes = await ask({
    title: 'Uninstall MedSearch?',
    text: (win ? 'Its settings, recent and saved searches, exports and the web data of its windows go to ' +
                 'the Recycle Bin, the app is removed, and MedSearch quits. API keys and library sign-ins ' +
                 'stay in Credential Manager, for a later install.'
               : 'The app, its settings, recent and saved searches, exports and the web data of its windows ' +
                 'go to the Trash, and MedSearch quits. API keys and library sign-ins stay in the Keychain, ' +
                 'for a later install.'),
    okLabel: win ? 'Move to the Recycle Bin and quit' : 'Move to Trash and quit',
    danger: true});
  if (!yes) return;
  let res, data = {};
  try {
    res = await fetch('/uninstall', {method: 'POST'});
    data = await res.json().catch(() => ({}));
  } catch (e) {
    fail('MedSearch did not answer: ' + e.message, "Couldn't uninstall MedSearch");
    return;
  }
  if (!res.ok || !data.ok) {
    fail(data.message || `MedSearch answered ${res.status}.`, "Couldn't uninstall MedSearch");
    return;
  }
  showToast(win ? 'MedSearch is quitting; its files go to the Recycle Bin.'
                : 'MedSearch is quitting; its files go to the Trash.', '');
}

let _failReturnFocus = null;
function fail(message, title) {
  const native = globalThis.__msNative;
  if (native && native.alert && native.alert(title || "Couldn't do that", message || '')) return;
  _pageFail(message, title);
}
function _pageFail(message, title) {
  document.getElementById('failTitle').textContent = title || "Couldn't do that";
  document.getElementById('failText').textContent  = message || '';
  _failReturnFocus = document.activeElement;
  openOverlay('failOverlay');
  setTimeout(() => document.getElementById('failOk').focus(), 30);
}
function closeFail() {
  closeOverlay('failOverlay');
  if (_failReturnFocus && _failReturnFocus.focus) _failReturnFocus.focus();
}

function showToast(msg, type) {
  const native = globalThis.__msNative;
  if (native && native.toast && native.toast(msg, type)) return;
  _pageToast(msg, type);
}
function _pageToast(msg, type) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.className   = 'toast show' + (type ? ' '+type : '');
  setTimeout(() => t.className = 'toast', 3500);
}

function escHtml(s) {
  return String(s)
    .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
    .replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}
function escAttr(s) {
  // For JS strings inside onclick="...". & first: the HTML parser decodes references before
  // the script runs, so a literal "&#39;" would end the string and break out.
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/\\/g, '\\\\')
    .replace(/'/g, "\\'")
    .replace(/"/g, '&quot;')
    .replace(/\n/g, ' ')
    .replace(/\r/g, '');
}

// ── Keyboard shortcut ──
document.addEventListener('keydown', e => {
  if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
    e.preventDefault();
    document.getElementById('searchInput').focus();
  }
});
