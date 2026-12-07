"""(b26 2026-12-06, PLAYER LAYER) CONVERSATION HOLD ON LOAD. The periods-under-load arm (arm-valve-held-pul-pa) lost listener silence
because the player's flourish roll started a hair tuck (reading seam p9-p10) and a stretch (p12-p13) in the gap between pieces of a
loaded reading, so the valve's hold was refused ("v2-fl-hair-tuck is not a loop"). `conversation` was false between pieces.
HOUSE_CONVERSATION_HOLD_ON_LOAD (repo default OFF): while <home>/logs/relief-valve-load.json says loaded AND `until` is ahead, the
conversation counts as ON. Quiet (no file / loaded false / until past / unreadable) = today. The setter's inputs are replayed from the
arm's own load samples (loaded true, until about 20-40 s ahead of each sample); module lifted from source (the script is a server)."""
import ast
import json
import random
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "scripts" / "house-conductor.py").read_text()
sys.path.insert(0, str(ROOT / "lib"))
import conductor as c  # noqa: E402
from conductor import Graph, Sequencer  # noqa: E402

_INVP = ROOT / "display" / "crissa-poses" / "inventory.json"      # a kit has no inventory: the Sequencer half then does not run there
INV = json.loads(_INVP.read_text()) if _INVP.exists() else None
# the arm's samples (seen, loaded, until) around its two seams: p9-p10 (hair tuck) and p12-p13 (stretch)
ARM = {"p9-p10": (1796537669.116, True, 1796537696.752), "p12-p13": (1796537683.125, True, 1796537710.458),
       "quiet": (1796537612.309, False, 1796537612.153), "past": (1796537711.0, True, 1796537710.458)}


def _fn():
    tree = ast.parse(SRC)
    out = []
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name == "load_holds_conversation":
            out.append(ast.get_source_segment(SRC, n))
    assert out, "load_holds_conversation is not in the conductor"
    return out[0]


def _load(tmp_path, monkeypatch=None):
    import types
    g = {"time": time, "json": json, "Path": Path, "_LOAD_HOLD": {"t": -9.0, "on": False},
         "crissa_home": types.SimpleNamespace(HOME=tmp_path), "crissa_home": types.SimpleNamespace(HOME=tmp_path)}
    exec("from __future__ import annotations\n" + _fn(), g)
    return g


def _write(p, loaded, until):
    p.write_text(json.dumps({"t": 0, "loaded": loaded, "until": until}))


@pytest.mark.parametrize("seam", ["p9-p10", "p12-p13"])
def test_a_loaded_seam_holds_the_conversation_and_so_the_flourish_roll(tmp_path, seam, monkeypatch):
    seen, loaded, until = ARM[seam]
    f = tmp_path / "load.json"
    _write(f, loaded, until)
    g = _load(tmp_path)
    assert g["load_holds_conversation"](seen + 0.5, f) is True
    if INV is None:
        return
    monkeypatch.setattr(c, "CONV_HOLD", True)
    s = Sequencer(Graph(INV["clips"], INV.get("pools") or {}, child_paths=INV.get("child_paths") or {}), rng=random.Random(5))
    s.entered("work")
    s.flourish_pct = 90
    for _ in range(5):
        s.wrapped()
    s.conversation = g["load_holds_conversation"](seen + 0.5, f)      # what the setter now hands the roll
    assert s.conversation_holds("v2-fl-hair-tuck") or s.conversation_holds("v2-fl-stretch") or not s.due()


@pytest.mark.parametrize("seam", ["quiet", "past"])
def test_quiet_is_unchanged_loaded_false_or_until_past(tmp_path, seam):
    seen, loaded, until = ARM[seam]
    f = tmp_path / "load.json"
    _write(f, loaded, until)
    assert _load(tmp_path)["load_holds_conversation"](seen + 0.5, f) is False


def test_no_file_or_garbage_is_quiet(tmp_path):
    g = _load(tmp_path)
    assert g["load_holds_conversation"](1.0, tmp_path / "none.json") is False
    f = tmp_path / "bad.json"
    f.write_text("{not json")
    assert g["load_holds_conversation"](1.0, f) is False


def test_the_default_home_file_is_read_with_a_short_cache(tmp_path):
    (tmp_path / "logs").mkdir()
    f = tmp_path / "logs" / "relief-valve-load.json"
    _write(f, True, 1000.0)
    g = _load(tmp_path)
    assert g["load_holds_conversation"](900.0) is True
    _write(f, False, 1000.0)
    assert g["load_holds_conversation"](900.2) is True            # inside the 0.5 s cache
    assert g["load_holds_conversation"](901.0) is False


def test_the_switch_is_off_by_default_and_the_setter_is_wired_behind_it():
    assert 'HOUSE_CONVERSATION_HOLD_ON_LOAD", "0"' in SRC
    i = SRC.index("self.seq.conversation = house_in_conversation()")
    seg = SRC[i:i + 400]
    assert "CONV_HOLD_ON_LOAD and not IS_BENCH and load_holds_conversation()" in seg
