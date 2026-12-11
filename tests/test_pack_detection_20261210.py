"""C6 step 4 (R4): NO tile, slot, tab or placeholder for a pack that is not installed, or that needs a graphics card this
computer lacks. Everything for a pack comes from detection (the manifests in the state home), never a fixed slot list.
A made-up second pack with a manifest gets its tile with no code change."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_panel_addons as A  # noqa: E402
import crissa_panel_v2 as v2  # noqa: E402
import crissa_pack_brain as pb  # noqa: E402

PANEL = json.loads((ROOT / "config" / "crissa-panel.json").read_text())
CFG2 = json.loads((ROOT / "config" / "crissa-panel-v2.json").read_text())


def _cfg(tmp_path):
    return {"addons": {"section": "Add-ons", "paths": [str(tmp_path / "panel.d")]}}


def _manifest(tmp_path, pid, title, hardware=None, name=None):
    d = tmp_path / "panel.d"
    d.mkdir(exist_ok=True)
    m = {"schema": "crissa-panel-addon/v1", "id": pid, "title": title,
         "tiles": [{"unit": "%s-board" % pid, "label": "%s board" % title}]}
    if hardware:
        m["needs"] = {"hardware": hardware}
    (d / (name or pid + ".json")).write_text(json.dumps(m))


def test_the_shipped_panel_has_no_fixed_slot():
    assert not PANEL["addons"].get("slots")


def test_with_no_pack_there_is_no_placeholder_and_no_slot(tmp_path):
    v = A.view(_cfg(tmp_path), [])
    assert v["missing"] == [] and v["tiles"] == [] and v["installed"] == []
    assert "slots" not in A.settings(_cfg(tmp_path))
    assert not hasattr(A, "placeholder")


def test_a_made_up_second_pack_gets_its_tile_with_no_code_change(tmp_path):
    _manifest(tmp_path, "sample", "Sample")
    v = A.view(_cfg(tmp_path), [])
    assert [t["label"] for t in v["tiles"]] == ["Sample board"] and v["missing"] == []
    plugins = [{"id": "sample", "name": "Sample", "version": "1", "tiles": 1, "tools": [], "documents": False, "board": None,
                "source": ["panel.d"]}]
    kit = [t for t in v2.view(CFG2, [], plugins=plugins)["tabs"] if t.get("loaded_by")][0]
    assert [p["id"] for p in kit["plugins"]] == ["sample"]


def test_a_pack_that_needs_a_card_has_no_tile_on_a_computer_without_one(tmp_path):
    _manifest(tmp_path, "needy", "Needy", hardware=["nvidia"])
    _manifest(tmp_path, "plain", "Plain")
    assert [t["label"] for t in A.view(_cfg(tmp_path), [], has_card=True)["tiles"]] == ["Needy board", "Plain board"]
    assert [t["label"] for t in A.view(_cfg(tmp_path), [], has_card=False)["tiles"]] == ["Plain board"]
    assert len(A.view(_cfg(tmp_path), [])["tiles"]) == 2          # card unknown: nothing is hidden for a fact nobody measured


def test_todays_pack_is_known_to_need_a_card_through_the_one_table(tmp_path):
    _manifest(tmp_path, "krew", "Krew")                             # an installed manifest that says nothing of a card
    assert A.view(_cfg(tmp_path), [], has_card=False)["tiles"] == []
    assert len(A.view(_cfg(tmp_path), [], has_card=True)["tiles"]) == 1


def _tabs(plugins, **kw):
    return [t["id"] for t in v2.view(CFG2, [], plugins=plugins, **kw)["tabs"]]


KREW = {"id": "krew", "name": "Krew", "version": "1", "tiles": 2, "tools": [], "documents": False, "source": ["panel.d"],
        "board": None}


def test_no_pack_installed_no_tab():
    assert "krew" not in _tabs([])
    assert "krew" in _tabs([KREW])
    assert "krew" in _tabs(None)                                    # no detection asked: the page is as it was


def test_installed_without_a_card_no_tab_and_the_kit_row_says_why(tmp_path):
    ids = _tabs([KREW], has_card=False, home=tmp_path)
    assert "krew" not in ids
    kit = [t for t in v2.view(CFG2, [], plugins=[KREW], has_card=False, home=tmp_path)["tabs"] if t.get("loaded_by")][0]
    assert [p["line"] for p in kit["plugins"]] == ["Krew: Installed. It needs a graphics card, so it is not shown on this computer."]


def test_the_download_stays_on_the_kit_tab_and_hides_a_card_pack_without_a_card(tmp_path):
    kit_root = tmp_path / "k"
    (kit_root / "config").mkdir(parents=True)
    (kit_root / "config" / "knowledge-release.json").write_text(json.dumps(
        {"repos": {"crissa": "https://github.com/acme/crissa"}, "packs": {}}))
    with_card = v2.view(CFG2, [], plugins=[], root=str(kit_root), env={}, has_card=True, home=tmp_path)
    kit = [t for t in with_card["tabs"] if t["id"] == "kit"][0]
    assert [d["id"] for d in kit["downloads"]] == ["tools", "krew"]
    no_card = v2.view(CFG2, [], plugins=[], root=str(kit_root), env={}, has_card=False, home=tmp_path)
    kit = [t for t in no_card["tabs"] if t["id"] == "kit"][0]
    assert [d["id"] for d in kit["downloads"]] == ["tools"]


def test_a_pack_with_a_manifest_declares_its_own_need(tmp_path):
    _manifest(tmp_path, "sample", "Sample", hardware=["nvidia"])
    assert pb.declared("sample", tmp_path).get("hardware") == ["nvidia"]
    sample = dict(KREW, id="sample", name="Sample")
    kit = [t for t in v2.view(CFG2, [], plugins=[sample], has_card=False, home=tmp_path)["tabs"] if t.get("loaded_by")][0]
    assert "needs a graphics card" in kit["plugins"][0]["line"]
