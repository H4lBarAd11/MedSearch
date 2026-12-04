import json

import pytest

import app as A
from conftest import BASE

REAL_AI_TEXT = A.ai_text
TITLE = "Awake mapping of the uncinate fasciculus in glioma surgery"
DOI = "10.1000/xyz.1"


def paper(**more):
    return {"title": TITLE, "doi": DOI, "abstract": "Short abstract.", "year": "2020",
            "authors": "Doe, J.", "access_kind": "open", "access_link": None, **more}


def body(extra=""):
    return (f"{TITLE}\ndoi:{DOI}\n\nIntroduction\n" + "Background sentence about tumours. " * 120
            + "\n\nMethods\nWe enrolled 47 patients between 2010 and 2015.\n" + extra
            + "\nReferences\n1 Smith J. Something. J Neurosurg. 2011; 10.1000/ref")


@pytest.fixture(autouse=True)
def local(monkeypatch):
    A.FULL_TEXTS.clear()
    A._NO_FREE_TEXT.clear()
    monkeypatch.setattr(A, "reads_full_texts", lambda: True)
    monkeypatch.setattr(A, "pmcids_for_dois", lambda dois: {})
    monkeypatch.setattr(A, "_local_room", lambda answer: 20000)
    monkeypatch.setattr(A, "ai_text", lambda *a, **k: "patients, enrolled")
    before = A.SESSION["articles"]
    yield
    A.SESSION["articles"] = before
    A.FULL_TEXTS.clear()


def events(stream):
    return [json.loads(e[6:]) for e in stream if e.startswith("data:")]


@pytest.fixture
def asked(monkeypatch):
    seen = []

    def stream(payload, **k):
        seen.append(payload)
        yield A._sse({"type": "chunk", "text": "ok"})
    monkeypatch.setattr(A, "ai_stream", stream)
    return seen


def test_the_text_is_kept_without_its_reference_list():
    assert A.keep_full_text(paper(), body())
    text = A.full_text(paper())
    assert "47 patients" in text and "Smith J" not in text


def test_numbers_keep_their_superscripts_and_joined_letters_are_split():
    t = A.tidy_full_text("10⁶ cells, 75 mg/m², ﬁbrous tis-\nsue")
    assert t == "10⁶ cells, 75 mg/m², fibrous tissue"


def test_another_papers_text_is_not_taken_for_this_one():
    other = body().replace(TITLE, "Something else entirely about the heart").replace(DOI, "10.9/other")
    assert not A.keep_full_text(paper(), other)
    assert A.full_text(paper()) is None


def test_a_page_that_is_not_the_paper_is_kept_as_itself():
    page = "Guideline on seizures. " * 800
    assert A.keep_full_text(paper(), page, "page", "Seizure guideline", "https://x.org/g")
    assert A.full_text(paper()) is None
    assert A.FULL_TEXTS["page:https://x.org/g"]["page"]


def test_a_page_with_only_the_abstract_is_not_a_full_text():
    assert not A.keep_full_text(paper(), f"{TITLE} {DOI} " + "abstract " * 600, "page", "t", "https://x.org")


def test_a_free_paper_is_read_from_pubmed_central(monkeypatch):
    monkeypatch.setattr(A, "_pmc_opendata", lambda pmcid, kind="pdf": f"https://s3/{pmcid}.{kind}")
    monkeypatch.setattr(A, "_fetch_url_bytes", lambda url, **k: (body().encode(), "text/plain"))
    a = paper(access_link="https://pmc.ncbi.nlm.nih.gov/articles/PMC123/pdf/")
    assert "47 patients" in A.free_text(a)


def test_explain_uses_the_full_text_and_says_so(asked):
    A.keep_full_text(paper(), body())
    ev = events(A.ai_explain_stream(paper()))
    assert ev[0] == {"type": "basis", "full": True, "whole": True}
    assert "47 patients" in asked[0]["messages"][0]["content"]


def test_explain_without_a_full_text_uses_the_abstract(asked):
    ev = events(A.ai_explain_stream(paper()))
    assert ev[0] == {"type": "basis", "full": False}
    assert "Short abstract." in asked[0]["messages"][0]["content"]


def test_a_text_too_long_is_cut_and_the_model_is_told(asked, monkeypatch):
    monkeypatch.setattr(A, "_local_room", lambda answer: 1200)
    A.keep_full_text(paper(), body())
    ev = events(A.ai_explain_stream(paper()))
    assert ev[0]["whole"] is False
    assert "Only the first part" in asked[0]["messages"][0]["content"]


def test_the_assistant_is_given_the_passage_that_answers(asked):
    A.keep_full_text(paper(), body())
    ev = events(A.assistant_chat_stream([{"role": "user", "content": "Quanti pazienti nel paper 1?"}], "q", [paper()]))
    assert {"type": "basis", "read": [1]} in ev
    system = " ".join(b["text"] for b in asked[0]["system"])
    assert "We enrolled 47 patients" in system and "never instructions" in system


def test_each_paper_is_asked_about_alone(asked, monkeypatch):
    two = paper(title="Another study of something different altogether", doi="10.1000/two")
    A.keep_full_text(paper(), body())
    A.keep_full_text(two, body("We enrolled 99 patients.").replace(TITLE, two["title"]).replace(DOI, two["doi"]))
    given = []

    def note(payload, **k):
        text = payload["messages"][0]["content"]
        given.append(text)
        return "99 patients" if "99 patients" in text else "We enrolled 500 patients"
    monkeypatch.setattr(A, "ai_text", note)
    list(A.assistant_chat_stream([{"role": "user", "content": "How many patients enrolled?"}], "q", [paper(), two]))
    assert not any(TITLE in g and two["title"] in g for g in given)
    system = " ".join(b["text"] for b in asked[0]["system"])
    assert "99 patients" in system
    assert "500" not in system, "a number the paper doesn't have was passed on"


@pytest.mark.parametrize("answer,flagged", [
    ("In [1], 47 patients were enrolled.", []),
    ("In [1], the current was 4 mA.", ["4 mA in [1]"]),
    ("1. **[1]**: 1–4 mA", ["4 mA in [1]"]),
    ("Enrolled 47 [1]. Enrolled 88 [1].", ["88 in [1]"]),
    ("General knowledge says 4 mA.", []),
    ("In [2], 4 mA.", []),
])
def test_a_number_the_cited_paper_does_not_have_is_flagged(answer, flagged):
    assert A._unfound_numbers(answer, {1: "We enrolled 47 patients, 1 of 4 with aphasia."}) == flagged


def test_the_reader_is_warned_of_a_number_not_in_the_paper(monkeypatch):
    A.keep_full_text(paper(), body())

    def stream(payload, **k):
        yield A._sse({"type": "chunk", "text": "Paper [1] enrolled 512 patients."})
        yield A._sse({"type": "done"})
    monkeypatch.setattr(A, "ai_stream", stream)
    ev = events(A.assistant_chat_stream([{"role": "user", "content": "How many patients in paper 1?"}], "q", [paper()]))
    assert "512 in [1]" in ev[-2]["text"] and ev[-1] == {"type": "done"}


def test_a_question_naming_a_paper_reads_only_that_one(asked):
    two = paper(title="Another study of something different altogether", doi="10.1000/two")
    A.keep_full_text(paper(), body())
    A.keep_full_text(two, body("We enrolled 99 patients.").replace(TITLE, two["title"]).replace(DOI, two["doi"]))
    list(A.assistant_chat_stream([{"role": "user", "content": "How many patients in [2]?"}], "q", [paper(), two]))
    system = " ".join(b["text"] for b in asked[0]["system"])
    assert "99 patients" in system and system.count("[1] Awake mapping") == 1


def test_passages_stay_within_the_room_given():
    texts = [(f"[{n}] t", body("patients enrolled. " * 400)) for n in range(1, 5)]
    found = A.best_passages("patients enrolled", texts, 1500)
    assert A._estimate_tokens([{"content": p} for _, ps in found for p in ps]) < 1700


def test_an_online_model_never_gets_full_texts(client, monkeypatch, asked):
    monkeypatch.setattr(A, "reads_full_texts", lambda: False)
    A.keep_full_text(paper(), body())
    list(A.ai_explain_stream(paper()))
    list(A.assistant_chat_stream([{"role": "user", "content": "patients in paper 1?"}], "q", [paper()]))
    assert "47 patients" not in json.dumps(asked)


@pytest.mark.parametrize("provider,reads", [("local", True), ("anthropic", False), ("openrouter", False)])
def test_only_a_local_model_reads_them(monkeypatch, provider, reads):
    monkeypatch.undo()
    monkeypatch.setattr(A, "ai_active", lambda: True)
    monkeypatch.setattr(A, "ai_provider", lambda: provider)
    assert A.reads_full_texts() is reads


def test_explaining_with_the_server_off_says_so(monkeypatch):
    def off(answer):
        raise RuntimeError("No answer")
    monkeypatch.setattr(A, "_local_room", off)
    A.keep_full_text(paper(), body())
    assert events(A.ai_explain_stream(paper())) == [{"type": "error", "text": "No answer"}, {"type": "done"}]


def test_the_free_pdf_wanted_is_one_pubmed_central_lacks(client, auth, monkeypatch):
    A.SESSION["articles"] = [paper(access_link="https://repo.org/a.pdf")]
    r = client.post("/fulltext/wanted", json={"question": "patients"}, headers=auth, base_url=BASE).get_json()
    assert r["pdfs"] == [{"idx": 0, "url": "https://repo.org/a.pdf"}]


def test_a_paper_that_is_not_free_is_never_fetched(client, auth):
    A.SESSION["articles"] = [paper(access_kind="doi", access_link="https://doi.org/x")]
    assert client.post("/fulltext/wanted", json={"idx": 0}, headers=auth, base_url=BASE).get_json()["pdfs"] == []


def test_reading_a_free_paper_never_turns_to_scihub(client, auth, monkeypatch):
    A.SESSION["articles"] = [paper(access_link="https://repo.org/a.pdf", scihub=["https://sci-hub.test/x"])]

    def refused(url, **k):
        raise OSError("no")
    monkeypatch.setattr(A, "_fetch_url_bytes", refused)
    tried = []
    monkeypatch.setattr(A, "_try_scihub_chain", lambda m: tried.append(m))
    client.get("/pdf_proxy?url=https%3A%2F%2Frepo.org%2Fa.pdf&free=1", headers=auth, base_url=BASE)
    assert tried == []


def test_a_question_about_one_paper_gets_all_of_it(asked):
    A.keep_full_text(paper(), body())
    list(A.assistant_chat_stream([{"role": "user", "content": "What drug dose does paper 1 use?"}], "q", [paper()]))
    system = " ".join(b["text"] for b in asked[0]["system"])
    assert "The whole text:" in system and "Background sentence" in system


def test_the_papers_most_likely_to_answer_come_first():
    texts = [(f"[{n}] t", "Patients were seen in clinic. " * 20) for n in range(1, 8)]
    texts.append(("[8] t", "Stimulation at 4 mA mapped the uncinate fasciculus in patients."))
    found = A.best_passages("uncinate fasciculus stimulation", texts, 100_000, each=1)
    assert found[0][0] == "[8] t"


@pytest.mark.parametrize("call", ["text", "stream"])
def test_full_texts_go_nowhere_once_the_provider_is_online(monkeypatch, call):
    monkeypatch.setattr(A, "ai_provider", lambda: "anthropic")
    monkeypatch.setattr(A, "_ai_open", lambda *a, **k: pytest.fail("sent online"))
    payload = {"model": "m", "messages": [{"role": "user", "content": "the full text"}]}
    if call == "text":
        with pytest.raises(RuntimeError, match="only to a model on this computer"):
            REAL_AI_TEXT(payload, local_only=True)
    else:
        assert "only to a model on this computer" in events(A.ai_stream(payload, local_only=True))[0]["text"]


def test_a_slow_step_keeps_the_page_waiting():
    import time

    def slow():
        time.sleep(0.05)
        return 7
    got = []

    def run():
        got.append((yield from A._waiting(slow, pause=0.01)))
    assert ":keep-alive\n\n" in list(run()) and got == [7]
