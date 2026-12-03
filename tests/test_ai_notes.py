"""Everything the AI writes says so, on screen and in an exported file."""
from pathlib import Path

import app as A
from conftest import article

ROOT = Path(__file__).resolve().parent.parent


def _exported(tmp_path, arts, synthesis=""):
    return Path(A.do_export(arts, "q", "md", synthesis, base=tmp_path)[0]).read_text(encoding="utf-8")


def test_an_exported_summary_says_ai_wrote_it(tmp_path):
    text = _exported(tmp_path, [article(oneliner="It works.")])
    assert "**AI summary:** _It works._" in text
    assert "Written by AI" in text.split("## 1.")[0]       # said before the first one


def test_an_exported_synthesis_says_ai_wrote_it(tmp_path):
    text = _exported(tmp_path, [article()], "All is well.")
    assert "Written by AI" in text.split("## AI Synthesis")[1].split("All is well.")[0]


def test_an_export_without_ai_text_has_no_warning(tmp_path):
    assert "Written by AI" not in _exported(tmp_path, [article()])


def test_every_screen_the_ai_writes_on_carries_the_note(client):
    page = client.get("/").get_data(as_text=True)
    for start in ('id="synthesisPanel"', 'id="explainOverlay"', 'id="assistantPanel"'):
        assert "ai-note" in page.split(start)[1][:1600], start
    assert "can be wrong" in page.split('id="panelAI"')[1][:1600]


def test_a_summary_on_a_card_is_named_as_the_ais_both_ways_it_arrives():
    js = (ROOT / "static/js/app.js").read_text(encoding="utf-8")
    assert js.count("AI summary: ${escHtml(") == 2


def test_the_setup_guide_says_it_in_both_languages():
    js = (ROOT / "static/js/app.js").read_text(encoding="utf-8")
    assert js.count("noteAi: '") == 2 and "${t.noteAi}" in js
