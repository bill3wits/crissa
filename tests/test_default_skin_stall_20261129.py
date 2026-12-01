"""Build 23's wait bridge: the cut's library.json names the stall pool (integrator for foreman ff, 2026-11-29).

scripts/crissa-kit-cut.sh does not read library.json from the library folder: scripts/kit-carry-library.py writes it from
the `library` block of config/crissa-default-skin.json at the cut's commit. So the stall role (HOUSE_STALL_PLAY plays one
clip of it) must be in that block, exactly the three films his eye passed, and no look_up / back_to_work in 23. Their
inventory rows (stall_rows) are as the intake wrote them: flourishes that start and end on the plate's hub, never
spoken over, never scheduled. Model-free, no ports."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIN = json.loads((ROOT / "config" / "crissa-default-skin.json").read_text(encoding="utf-8"))
STALL = ["v2-stall-keys", "v2-stall-glance", "v2-stall-smile"]


def test_the_cuts_library_block_names_exactly_the_three_stall_films():
    roles = SKIN["library"]["roles"]
    assert roles["stall"] == STALL
    assert "look_up" not in roles and "back_to_work" not in roles          # not in 23 (foreman ff 11-29)


def test_each_stall_row_is_never_spoken_over_and_never_scheduled():
    rows = SKIN["library"]["stall_rows"]
    assert sorted(rows) == sorted(STALL)
    for k, r in rows.items():
        assert r["speech"] is False and r["scheduled"] is False, k
        assert r["role"] == "flourish" and r["start"] == "down" and r["end"] == "down" and r["element"] is True, k
        assert r["file"] == "clip-%s.mp4" % k


def test_the_carry_writes_the_stall_role_into_library_json(tmp_path):
    spec = importlib.util.spec_from_file_location("kit_carry_library_stall", ROOT / "scripts" / "kit-carry-library.py")
    kc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kc)
    pack, lib = tmp_path / "pack", tmp_path / "lib"
    pack.mkdir()
    lib.mkdir()
    (pack / "FILM-PROVENANCE.json").write_text("{}")
    (lib / "inventory.json").write_text(json.dumps({"clips": {}}))
    out = kc.carry(pack, lib, "crissa-desk-v2", dict(SKIN["library"]))
    written = json.loads((Path(out["dest"]) / "library.json").read_text())
    assert written["roles"]["stall"] == STALL
    # the folder's own inventory.json is carried as it is: the block's rows are a record, never merged into it
    assert json.loads((Path(out["dest"]) / "inventory.json").read_text()) == {"clips": {}}


CUT_FOLDER = Path.home() / "scratch-cut19" / "lib" / "crissa-desk-v2-cut23-20261129"


def test_the_block_matches_the_build_23_cut_folder_when_it_is_here():
    inv = CUT_FOLDER / "inventory.json"
    if not inv.is_file():
        return                                    # another machine: the block's own rows are checked above
    clips = json.loads(inv.read_text(encoding="utf-8"))["clips"]
    for k in STALL:
        assert clips.get(k) == SKIN["library"]["stall_rows"][k], k
        assert (CUT_FOLDER / ("clip-%s.mp4" % k)).is_file(), k
