"""Build 31 (12-27, Render proof kit fault 1.7-7): the rest key takes the brain's start / stop road from the boot-brain store
(brain-roads.json, brains[boot]) when the brain answering cannot be told, and never hands back the start file's fixed road
when the store holds rows and has refused. Store missing or empty = the road as built. STAND-INS ONLY."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))

import test_render_rest_roads_20261224 as roads  # noqa: E402
import test_render_rest_20261224 as base  # noqa: E402
import crissa_render_page as rp  # noqa: E402
import crissa_render_rest as rest  # noqa: E402

ON = roads.ON
Q4 = {"start": ["bash", "/opt/brains/qwen4.sh", "start"], "stop": ["bash", "/opt/brains/qwen4.sh", "stop"]}
NEMO = {"start": ["bash", "/opt/brains/nemotron.sh", "start"], "stop": ["bash", "/opt/brains/nemotron.sh", "stop"]}


@pytest.fixture(autouse=True)
def _belt(monkeypatch, tmp_path):
    monkeypatch.setattr(rp, "SPAWN", lambda fn: fn())
    monkeypatch.setattr(rp, "ON_AIR", lambda: "")
    monkeypatch.setattr(rp, "_agent_name", lambda: "Crissa")
    monkeypatch.setenv("CRISSA_RENDER_REST_LIVE_ROADS", "0")
    monkeypatch.setattr(rest, "_PLAN_KEPT", {}, raising=False)
    monkeypatch.setenv("CRISSA_SYSTEMD_USER_DIR", str(tmp_path / "no-units"))
    monkeypatch.setenv("CRISSA_SYSTEMD_EXTRA_DIRS", "")
    monkeypatch.delenv("CRISSA_BRAIN_SWAP_ROAD", raising=False)


def test_with_the_boot_brain_stored_as_a_second_brain_the_rest_key_walks_that_one(tmp_path, monkeypatch):
    w = roads.World(tmp_path, serving=None)                        # which brain answers cannot be told
    roads._store(tmp_path, {"qwen4": Q4, "nemotron": NEMO}, boot="nemotron")
    b = rest.roads(tmp_path, ON, w)["brain"]
    assert b is not None and b["source"] == "roads"
    assert b["stop"]["argv"] == NEMO["stop"] and b["start"]["argv"] == NEMO["start"]
    assert "boot brain" in b["from"] and b["start"]["argv"] != roads.START      # not the start file's fixed brain
    base._rig(tmp_path, monkeypatch, world=w)
    got = rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=6.0)
    assert got["ok"] is True
    assert "brain stop: bash /opt/brains/nemotron.sh stop" in w.log
    assert "brain start: bash /opt/brains/nemotron.sh start" in w.log
    assert not any("my-brain" in x for x in w.log)


def test_the_answering_brain_still_wins_over_the_boot_brain(tmp_path):
    w = roads.World(tmp_path, serving=("qwen4",))
    roads._store(tmp_path, {"qwen4": Q4, "nemotron": NEMO}, boot="nemotron")
    assert rest.roads(tmp_path, ON, w)["brain"]["stop"]["argv"] == Q4["stop"]


def test_a_boot_brain_with_no_whole_pair_gives_no_road_not_the_start_files(tmp_path):
    w = roads.World(tmp_path, serving=None)
    roads._store(tmp_path, {"nemotron": {"start": NEMO["start"]}, "qwen4": Q4}, boot="nemotron")
    p = rest.roads(tmp_path, ON, w)
    assert p["brain"] is None and "boot brain" in p["brain_note"]


def test_a_store_that_refuses_never_hands_back_the_start_files_brain(tmp_path):
    w = roads.World(tmp_path, serving=("other-brain",))             # known, and nothing stored for it
    roads._store(tmp_path, {"qwen4": Q4}, boot="qwen4")
    p = rest.roads(tmp_path, ON, w)
    assert p["brain"] is None and "other-brain" in p["brain_note"]
    h = rest.hover(p, "Crissa", "SDXL")
    assert "docker stop my-brain" not in h


def test_a_store_missing_or_empty_is_the_road_as_built(tmp_path):
    w = roads.World(tmp_path, serving=None)
    b = rest.roads(tmp_path, ON, w)["brain"]                         # no store file
    assert b["start"]["argv"] == roads.START and b["stop"]["argv"] == ["docker", "stop", "my-brain"]
    (tmp_path / "brain-roads.json").write_text(json.dumps({"boot": "", "brains": {}}))
    b2 = rest.roads(tmp_path, ON, roads.World(tmp_path, serving=None))["brain"]
    assert b2["start"]["argv"] == roads.START and b2["stop"]["argv"] == ["docker", "stop", "my-brain"]
    assert w.serving_asked == 0
