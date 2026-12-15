"""THE STALL POOL ON A REAL LIBRARY FOLDER (2026-11-29; pre-check A's player answered every stall "the library names no
stall clip on down"). The cause was the library the scratch player WORE: lib/crissa_avatar.pose_dir reads only the `key` of
avatar.json (its `dir` is never read) and a shipped key wins, so the player wore the kit's own libraries/crissa-desk-v2,
which has no stall role. These tests load real json files the way the player does (inventory.json, Graph, avatar.roles
from the folder's library.json) and pin: the cut's library for build 23 holds the pool, the kit's 1.0.23 copy does not,
and the player's start log says which ("stall pool: 3 clips on down: ..." or the reason for 0)."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import avatar  # noqa: E402
import tool_work_down as T  # noqa: E402
from conductor import Graph  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "stall-lookup-20261129"
COND = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
# 8 since 92c4547b1 (fold4 blocker D, 2026-12-06: the six pause films joined the three stall films' pool, so the wait has more to play)
STALLS = ["v2-stall-keys", "v2-stall-glance", "v2-stall-smile", "v2-stall-sip", "v2-pause-hair", "v2-pause-fist", "v2-pause-sip-quick", "v2-pause-swallow"]
CUT23 = STALLS[:3]          # the build-23 cut folder's inventory (the fixture) holds only these three of the eight named


@pytest.fixture(autouse=True)
def _no_manifest(monkeypatch, tmp_path):
    # no avatars/*/manifest.json names these folders (the kit's crissa and lila manifests name display/*-poses)
    monkeypatch.setenv("HOUSE_AVATARS_DIR", str(tmp_path / "no-avatars"))


def _player_graph(folder: Path) -> Graph:
    """The player's own read (house-conductor main): inventory.json -> Graph; roles = avatar.roles(POSE_DIR)."""
    inv = json.loads((folder / "inventory.json").read_text(encoding="utf-8"))
    g = Graph(inv["clips"], inv.get("pools") or {}, child_paths=inv.get("child_paths") or {}, kit=inv.get("kit") or {})
    g.roles = avatar.roles(str(folder))
    g.listen_loop = avatar.listen_loop(str(folder))
    return g


@pytest.fixture
def cut23(tmp_path) -> Path:
    """The cut's library for 23: its inventory + library.json written from the default-skin block (kit-carry-library)."""
    d = tmp_path / "crissa-desk-v2"
    d.mkdir()
    shutil.copy(FIX / "cut23" / "inventory.json", d / "inventory.json")
    meta = dict(json.loads((ROOT / "config" / "crissa-default-skin.json").read_text(encoding="utf-8")).get("library") or {})
    meta.setdefault("name", "crissa-desk-v2")
    (d / "library.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    return d


def test_the_cuts_library_holds_the_three_stalls_on_her_hub(cut23):
    g = _player_graph(cut23)
    assert g.roles.get("stall") == STALLS
    assert T.role_clips(g, "stall", "down") == CUT23
    assert g.start(g.listen_loop) == "down"


def test_the_kits_shipped_1023_library_has_no_stall_role():
    """What pre-check A's player wore: the kit install's own libraries/crissa-desk-v2."""
    g = _player_graph(FIX / "kit-1.0.23")
    assert "stall" not in g.roles and T.role_clips(g, "stall", "down") == []


def test_the_report_names_the_pool_it_found(cut23):
    g = _player_graph(cut23)
    line = T.stall_pool_report(g, "down", str(cut23))
    assert line == "stall pool: 3 clips on down: v2-stall-keys, v2-stall-glance, v2-stall-smile (%s)" % cut23


def test_the_report_says_why_the_pool_is_empty(cut23, tmp_path):
    g = _player_graph(FIX / "kit-1.0.23")
    assert T.stall_pool_report(g, "down") == "stall pool: 0 clips: the library names no 'stall' role"
    g = _player_graph(cut23)
    for k in STALLS:                               # the role named, the films missing from the inventory
        g.clips.pop(k, None)
    assert "none of them in this library's inventory" in T.stall_pool_report(g, "down")
    g = _player_graph(cut23)
    assert "starts on down" in T.stall_pool_report(g, "back")        # the films are on another hub than the one asked


def test_the_player_prints_the_pool_at_its_start_under_the_switch():
    i = COND.index('        print("[conductor] listen loop: %s" % e, flush=True)\n')
    after = COND[i:i + 700]
    assert "    if STALL_PLAY:\n" in after and "tool_work_down.stall_pool_report(graph, _sh, str(POSE_DIR))" in after
    assert 'print("[conductor] stall pool: unreadable (%s)" % e, flush=True)' in after


def test_the_stall_pool_lookup_lines_are_still_in_the_player():
    """What this test protected (builder B1, e48eb34c1): the player's start-log lookup lines stay in the player. It used to demand
    ZERO deleted lines in the whole player since a November commit (git numstat against aa53ea5e3), which went red as soon as any
    later build rewrote any other line (red since before build 28). Re-pinned 12-13 to the lines themselves."""
    lines = [
        "    if STALL_PLAY:\n",
        '            _sh = graph.start(graph.listen_loop or "") or graph.start(seq.now or "") or "down"\n',
        '            print("[conductor] %s" % tool_work_down.stall_pool_report(graph, _sh, str(POSE_DIR)), flush=True)\n',
        "        except Exception as e:  # noqa: BLE001 - a report, never costs the boot\n",
        '            print("[conductor] stall pool: unreadable (%s)" % e, flush=True)\n',
    ]
    for ln in lines:
        assert ln in COND, ln
    assert COND.count("tool_work_down.stall_pool_report(") == 1      # one lookup, not copied around
