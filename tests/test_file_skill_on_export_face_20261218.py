"""b30 12-18 (his ruling: the file skill ships ON so every document export gets the face check; review C2, S1):
the shipped defaults, the fence acting by default, add_document by path inside the same place rules, the export face check
refusing without a fresh face, and the panel's honest words. No port, no card: presence and the camera are fakes."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "modules" / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import file_skill_call as FS  # noqa: E402
from crissa_bridge import tool_gate_call as TGC  # noqa: E402
import crissa_privacy_mode as PM  # noqa: E402


def _defaults():
    return json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())


def test_the_kit_ships_the_file_skill_and_the_export_face_on():
    d = _defaults()
    e = d["env"]
    assert e["CRISSA_FILE_SKILL"] == "1" and e["CRISSA_FILE_SKILL_TURN_FENCE"] == "1" and e["CRISSA_EXPORT_FRESH_FACE"] == "1"
    assert "ON in the kit" in d["why"]["CRISSA_FILE_SKILL"] and d["why"]["CRISSA_EXPORT_FRESH_FACE"]


def test_the_fence_acts_with_the_shipped_defaults(monkeypatch):
    for k, v in _defaults()["env"].items():
        if k in ("CRISSA_FILE_SKILL", "CRISSA_FILE_SKILL_TURN_FENCE"):
            monkeypatch.setenv(k, v)             # what the launcher exports from the shipped defaults
    assert FS.on() and FS.fence_on()


@pytest.fixture
def skill(monkeypatch, tmp_path):
    home = tmp_path / "home"
    (home / "documents").mkdir(parents=True)
    (home / "share").mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CRISSA_FILE_SKILL", "1")
    from crissa_bridge import local_docs, own_tools
    monkeypatch.setattr(local_docs, "default_docs_dir", lambda *a, **k: home / "documents")
    monkeypatch.setattr(local_docs, "_allowed_roots", lambda *a, **k: [home / "documents"])
    monkeypatch.setattr(local_docs, "_outputs_dir", lambda *a, **k: home / "outputs")
    monkeypatch.setattr(own_tools, "DOCS", tmp_path / "memdocs")
    monkeypatch.setattr(own_tools, "_permit", lambda *a, **k: None)
    monkeypatch.setattr(own_tools, "refresh", lambda *a, **k: None)
    return home, own_tools


def test_add_document_by_path_refuses_a_file_just_because_it_is_under_home(skill, monkeypatch):
    home, own = skill
    cfg = home / ".config" / "gh"
    cfg.mkdir(parents=True)
    (cfg / "hosts.yml").write_text("github.com:\n  oauth_token: abc\n")
    (home / "notes.txt").write_text("a plain note in home, outside her folders")
    assert own.add_document(title="x", path=str(cfg / "hosts.yml")).startswith("NOT DONE")      # a hidden login file: never
    monkeypatch.setenv("CRISSA_FILE_SKILL", "0")                                               # skill off: her folders only
    assert own.add_document(title="x", path=str(home / "notes.txt")).startswith("NOT DONE")
    assert not own.DOCS.exists() or not list(own.DOCS.glob("*.md"))


def test_add_document_by_path_still_takes_a_file_in_her_documents_folder(skill):
    home, own = skill
    (home / "documents" / "memo.md").write_text("The memo says the loan is 4 million.")
    assert own.add_document(title="Memo", path=str(home / "documents" / "memo.md")).startswith("added:")


def test_the_fence_counts_add_document_by_path_as_opening_a_file(skill, monkeypatch):
    home, own = skill
    monkeypatch.setenv("CRISSA_FILE_SKILL_TURN_FENCE", "1")
    monkeypatch.setattr(FS, "office", lambda: False)
    monkeypatch.setattr(FS, "named_roots", lambda: [("documents", home / "documents")])
    monkeypatch.setattr(FS, "_privacy_mod", lambda: (None, None))
    FS.new_turn()
    (home / "x.txt").write_text("private")
    assert FS.fence_check("add_document", {"path": str(home / "x.txt")}) is None      # the read goes (it is then refused by the places)
    assert FS.fence_check("web_search", {"query": "q"}) == FS.FENCE_READ_FIRST          # and outside calls are paused after it
    FS.new_turn()


@pytest.fixture
def gate(monkeypatch, tmp_path):
    monkeypatch.setattr(TGC, "HOME", tmp_path)
    monkeypatch.setenv("CRISSA_TOOL_GATE", "off")
    monkeypatch.setenv("CRISSA_EXPORT_FRESH_FACE", "1")
    seen = {"fresh": False, "look": []}
    monkeypatch.setattr(TGC, "FACE_NOW", lambda: (seen["fresh"], 5.0))
    monkeypatch.setattr(TGC, "LOOK_ASK", lambda why: seen["look"].append(why))
    monkeypatch.setattr(TGC, "state", lambda: ("home", False, True))
    monkeypatch.setattr(TGC, "_rules", lambda: {"secure_room": False, "fresh_face_exports": True})
    TGC.EXPORT_LISTS.clear()
    out = tmp_path / "outputs"
    out.mkdir()
    monkeypatch.setattr(FS, "_outputs_root", lambda: out)
    monkeypatch.setattr(FS, "_share_root", lambda cfg=None: tmp_path / "share")
    (tmp_path / "share").mkdir()
    yield seen, tmp_path
    TGC.EXPORT_LISTS.clear()


def test_a_file_written_to_the_share_is_refused_without_a_fresh_face_and_goes_with_one(gate):
    seen, home = gate
    r = TGC.decide_call("write_file", {"path": str(home / "share" / "memo.md"), "content": "x"})
    assert r
    assert "fresh look" in r and seen["look"] == ["export_face"]
    seen["fresh"] = True
    assert TGC.decide_call("write_file", {"path": str(home / "share" / "memo.md"), "content": "x"}) is None


def test_a_bare_name_goes_to_the_share_and_asks_too(gate):
    seen, _home = gate
    assert TGC.decide_call("write_file", {"path": "memo.md", "content": "x"})
    assert TGC.decide_call("append_to_file", {"path": "memo.md", "content": "x"})


def test_a_file_kept_in_her_outputs_folder_asks_nothing(gate):
    seen, home = gate
    assert TGC.decide_call("write_file", {"path": str(home / "outputs" / "a.md"), "content": "x"}) is None
    assert seen["look"] == []


def test_a_slide_deck_export_needs_the_fresh_face_other_blackboard_verbs_do_not(gate):
    seen, _h = gate
    assert TGC.decide_call("blackboard", {"action": "export_deck"})
    assert TGC.decide_call("blackboard", {"verb": "export_deck"})
    assert TGC.decide_call("blackboard", {"action": "set"}) is None
    seen["fresh"] = True
    assert TGC.decide_call("blackboard", {"action": "export_deck"}) is None


def test_an_unreadable_face_fails_closed(gate, monkeypatch):
    _s, home = gate
    monkeypatch.setattr(TGC, "FACE_NOW", None)
    assert TGC.decide_call("write_file", {"path": str(home / "share" / "m.md"), "content": "x"})


def test_report_only_lets_the_write_go(gate, monkeypatch):
    _s, home = gate
    monkeypatch.setenv("CRISSA_EXPORT_FRESH_FACE", "report")
    assert TGC.decide_call("write_file", {"path": str(home / "share" / "m.md"), "content": "x"}) is None


def test_the_panel_says_watching_only_until_the_switch_is_on():
    assert PM.enforcement({}) == {"secure_room": "report", "fresh_face_exports": "report"}
    assert PM.enforcement({"CRISSA_EXPORT_FRESH_FACE": "1"})["fresh_face_exports"] == "on"
    assert PM.enforcement({"CRISSA_SECURE_ROOM_DOCS": "0"})["secure_room"] == "off"
    v = PM.view(Path("/nonexistent-home-x"), {"CRISSA_PRIVACY_MODE": "1", "CRISSA_EXPORT_FRESH_FACE": "1"})
    assert v["enforcement"] == {"secure_room": "report", "fresh_face_exports": "on"}
    js = (ROOT / "display" / "crissa-panel-privacy.js").read_text()
    assert "Watching only" in js and 'D.custom.fresh_face_exports?"On":"Off"' not in js
