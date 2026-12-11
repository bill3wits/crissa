"""Landing 2, file 1 (crissa_menu): the menu's lines wear the worn agent's name and pronouns; with no worn agent the view and every
action result are byte-identical to the unfiltered ones (the house included). The "her" rule is pinned on the real lines."""
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import crissa_home as zh  # noqa: E402
import crissa_menu as zm  # noqa: E402

HE = {"id": "bash", "name": "Bash", "pronoun": {"subject": "he", "object": "him", "possessive": "his"}}
THEY = {"id": "x", "name": "Sam", "pronoun": {"subject": "they", "object": "them", "possessive": "their"}}


@pytest.fixture
def home():
    return Path(tempfile.mkdtemp())


def _view(h, **kw):
    # build 26 adds the new menu's own keys (v2, page_v2, her_name) to the view; they are not lines of text
    v = zm.view(h, ear_up=lambda: True, presence={"headcount": 0, "people": []}, **kw)
    return {k: x for k, x in v.items() if k not in ("v2", "page_v2", "her_name")}


def _raw(h):
    return zm._view_raw(h, ear_up=lambda: True, presence={"headcount": 0, "people": []})


def test_off_the_view_is_the_unfiltered_one_byte_for_byte(home, monkeypatch):
    monkeypatch.setattr(zh, "_worn_agent", lambda: None)
    assert _view(home) == _raw(home)
    assert "Crissa" in str(_view(home)), "the lines still say Crissa when nobody else is worn"


def test_off_an_action_result_is_the_unfiltered_one(home, monkeypatch):
    monkeypatch.setattr(zh, "_worn_agent", lambda: None)
    assert zm.act("nonsense", {}, home) == zm._act_raw("nonsense", {}, home)


def test_a_worn_agent_changes_the_name_and_pronouns_in_the_menus_lines(home, monkeypatch):
    monkeypatch.setattr(zh, "_worn_agent", lambda: HE)
    v = _view(home)
    assert v["desk"]["label"] == "Back to Bash's desk"
    assert v["agent"]["ask"].startswith("Close Agent? Bash stops listening and speaking and the agent's window closes")
    assert "Everything of Bash stops: the Wall, the agent's window, voice and ear" in v["stop"]["ask"]
    assert "Start Bash again with the dock icon" in v["stop"]["ask"]
    lines = " | ".join(v["help"]["lines"])
    assert "The Bash key" in lines and "Started in a terminal: Ctrl-C there also stops Bash." in lines
    assert "Start Bash again: " in lines and "Bash's settings, logs and voice prints are in " in lines


def test_the_her_rule_on_the_real_menu_lines():
    f = lambda s: zh.agent_text(s, HE)  # noqa: E731
    assert f("Back to her desk") == "Back to his desk"
    assert f("say something to her, then choose it again") == "say something to him, then choose it again"
    assert f("Start her again with her dock icon") == "Start him again with his dock icon"
    assert f("Anyone at this computer talks to her; she learns who after each line.") == "Anyone at this computer talks to him; he learns who after each line."
    assert f("Every line she says is held") == "Every line he says is held"
    assert f("+ moves her lips earlier") == "+ moves his lips earlier"
    assert f("Her settings") == "His settings" and f("She is going back to her desk.") == "He is going back to his desk."
    assert f("stops her listening and speaking and closes her window") == "stops him listening and speaking and closes his window"
    assert f("Crissa's window") == "Bash's window"
    assert zh.agent_text("they see her.", THEY) == "they see them." and zh.agent_text("Her window", THEY) == "Their window"
    assert zh.agent_text("Anything else", HE) == "Anything else"


def test_a_librarys_title_is_its_product_name_and_stays(monkeypatch):
    monkeypatch.setattr(zh, "_worn_agent", lambda: HE)
    obj = {"looks": [{"title": "Crissa desk v2", "label": "Crissa"}], "ask": "Crissa stops", "note": 3}
    out = zh.agent_tree(obj)
    assert out["looks"][0]["title"] == "Crissa desk v2" and out["ask"] == "Bash stops" and out["note"] == 3
