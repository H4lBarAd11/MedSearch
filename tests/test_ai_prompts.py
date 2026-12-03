"""What the AI is given and asked: the abstracts, whole where they fit, and nothing to invite a guess."""
import pytest

import app as A
from conftest import article


@pytest.fixture
def asked(monkeypatch):
    sent = []
    monkeypatch.setattr(A, "ai_active", lambda: True)
    monkeypatch.setattr(A, "ai_stream", lambda payload, **k: iter(sent.append(payload) or ()))
    return sent


def _prompt(asked):
    return asked[-1]["messages"][0]["content"]


def test_a_synthesis_reads_whole_abstracts(asked):
    list(A.ai_synthesis_stream("q", [article(abstract="word " * 300 + "THE RESULT", oneliner="made of it")]))
    assert "THE RESULT" in _prompt(asked) and "made of it" not in _prompt(asked)


def test_a_summary_stands_in_for_a_missing_abstract(asked):
    list(A.ai_synthesis_stream("q", [article(abstract="", oneliner="made of it")]))
    assert "made of it" in _prompt(asked)


@pytest.mark.parametrize("lengths, room, kept", [
    ([100, 200], 300, [100, 200]),
    ([1000, 3000, 5000], 6000, [1000, 2500, 2500]),
    ([5000] * 20, 1000, [400] * 20),
    ([0, 900], 500, [0, 500]),
    ([], 500, [])])
def test_long_abstracts_are_cut_first_and_say_so(lengths, room, kept):
    texts = A._fit_abstracts(["x" * n for n in lengths], room)
    assert [len(t.replace(" [cut here]", "")) for t in texts] == kept
    assert ["cut here" in t for t in texts] == [k < n for k, n in zip(kept, lengths)]


def test_retraction_is_mentioned_only_when_a_paper_is_retracted(asked):
    list(A.ai_synthesis_stream("q", [article(abstract="a")]))
    assert "RETRACTED" not in _prompt(asked)
    list(A.ai_synthesis_stream("q", [article(abstract="a", retraction="retracted")]))
    assert "Do not rely on any article marked [RETRACTED]" in _prompt(asked)


def test_explain_is_told_to_keep_to_the_abstract(asked):
    list(A.ai_explain_stream(article(abstract="a")))
    assert "Not stated in the abstract." in _prompt(asked)


@pytest.mark.parametrize("said, shown", [
    ("It works. (12 words)", "It works."), ("It works. [1 word].", "It works."),
    ("It works in (24 patients).", "It works in (24 patients)."), ("It works.", "It works."), ("", None)])
def test_a_count_of_words_is_taken_off_a_summary(asked, monkeypatch, said, shown):
    monkeypatch.setattr(A, "ai_text", lambda *a, **k: said)
    assert A.ai_oneliner("t", "a") == shown
