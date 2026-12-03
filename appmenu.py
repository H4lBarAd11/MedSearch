# MedSearch — what its menu bar item and its tray icon both offer.
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
"""What the macOS menu bar item and the Windows tray icon share."""
from __future__ import annotations

import json
import threading

SOURCES = [
    ("pubmed",         "PubMed"),
    ("guidelines",     "Guidelines"),
    ("cochrane",       "Cochrane"),
    ("clinicaltrials", "ClinicalTrials.gov"),
    ("arxiv",          "arXiv"),
    ("scopus",         "Scopus"),
    ("wos",            "Web of Science"),
    ("europepmc",      "Europe PMC"),
    ("openalex",       "OpenAlex"),
    ("crossref",       "Crossref"),
    ("core",           "CORE"),
    ("ieee",           "IEEE Xplore"),
    ("semanticscholar", "Semantic Scholar"),
    ("bookshelf",      "NCBI Bookshelf"),
    ("openlibrary",    "Open Library"),
    ("googlebooks",    "Google Books"),
    ("all",            "All sources"),
]
LABELS = dict(SOURCES)
RECENTS_SHOWN = 6
PAGE_ANSWER_WAIT = 1.0     # seconds

QUICK_SEARCH_TITLE = "MedSearch quick search"


def quick_search_hint(source: str) -> str:
    return (f"Search {LABELS.get(source, 'PubMed')} "
            "(change the source under Default source in this menu).")


def short(query: str) -> str:
    return query if len(query) <= 60 else query[:57] + "…"


def search_js(query: str, source: str) -> str:
    return f"runSearchWithSource({json.dumps(query)}, {json.dumps(source)}, 0)"


def page_closed_a_dialog(window, wait: float = PAGE_ANSWER_WAIT) -> bool:
    """True only if the page says it closed a dialog: any failure counts as no, so the window
    can always close. Call it off the GUI thread: evaluate_js needs that thread."""
    answer = []

    def ask():
        try:
            answer.append(window.evaluate_js(
                "typeof closeTopDialog === 'function' && closeTopDialog() === true"))
        except Exception:
            pass

    t = threading.Thread(target=ask, daemon=True)
    t.start()
    t.join(wait)
    return bool(answer) and answer[0] is True
