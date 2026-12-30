"""b31 M1 (rest-roads): the Render page's rest reads the brain's road from the brain-swap store
(lib/crissa_brain_roads.py) when the store holds a WHOLE start + stop pair for the brain answering now. Half a pair or an
unknown brain = the road as built, with one line saying so. CRISSA_BRAIN_SWAP_ROAD=0 = the store is not read: the old road,
byte for byte. The store is only READ. STAND-INS ONLY: no launcher, command, brain, docker or card."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))

import test_render_rest_20261224 as base  # noqa: E402
import crissa_render_page as rp  # noqa: E402
import crissa_render_rest as rest  # noqa: E402

START = ["docker", "start", "my-brain"]
STORE_START = ["bash", "/opt/brains/qwen4.sh", "start"]
STORE_STOP = ["bash", "/opt/brains/qwen4.sh", "stop"]
ON = dict(base.ON)


class World(base.World):
    """The base stand-in + the name the brain answering now goes by (a list of keys; None = cannot be told)."""

    def __init__(self, home, *, serving=("qwen4", "Qwen4"), **kw):
        super().__init__(home, **kw)
        self.serving = serving
        self.serving_asked = 0

    def serving_keys(self):
        self.serving_asked += 1
        return None if self.serving is None else list(self.serving)


def _store(home, brains, boot="qwen4"):
    (Path(home) / "brain-roads.json").write_text(json.dumps({"boot": boot, "brains": brains}))


WHOLE = {"qwen4": {"start": STORE_START, "stop": STORE_STOP}}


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
    yield


def test_a_stored_whole_pair_for_the_answering_brain_is_the_road(tmp_path):
    w = World(tmp_path)
    _store(tmp_path, WHOLE)
    b = rest.roads(tmp_path, ON, w)["brain"]
    assert b["start"] == {"kind": "command", "argv": STORE_START}
    assert b["stop"] == {"kind": "command", "argv": STORE_STOP}
    assert b["source"] == "roads" and "brain-roads.json" in b["from"]
    assert b["how_stop"] == "bash /opt/brains/qwen4.sh stop" and b["how_start"] == "bash /opt/brains/qwen4.sh start"
    assert w.log == []                                                  # reading a pair walks no road


def test_the_store_wins_over_the_start_file_and_the_unit(tmp_path):
    w = World(tmp_path, unit_file=True, unit_running=True)
    _store(tmp_path, WHOLE)
    b = rest.roads(tmp_path, ON, w)["brain"]
    assert b["source"] == "roads" and b["stop"]["argv"] == STORE_STOP


def test_the_key_is_matched_whatever_its_case_and_by_any_name_the_brain_goes_by(tmp_path):
    w = World(tmp_path, serving=("QWEN4",))
    _store(tmp_path, WHOLE)
    assert rest.roads(tmp_path, ON, w)["brain"]["source"] == "roads"
    w2 = World(tmp_path, serving=("nothing-stored", "qwen4"))
    assert rest.roads(tmp_path, ON, w2)["brain"]["source"] == "roads"


def test_half_a_pair_gives_no_road_and_a_line_says_so(tmp_path):
    # (b31 render-fixes 12-27) the store holds rows and refused: the start file's fixed road is not handed back
    w = World(tmp_path)
    _store(tmp_path, {"qwen4": {"start": STORE_START}})
    p = rest.roads(tmp_path, ON, w)
    assert p["brain"] is None
    assert "stores only a start command" in p["brain_note"] or "no stop command" in p["brain_note"]
    assert p["brain_note"] in rest.hover(p, "Crissa", "SDXL") or p["brain_note"] in rest.report_words(p, "SDXL")


def test_a_brain_that_cannot_be_told_and_no_boot_pair_gives_no_road(tmp_path):
    w = World(tmp_path, serving=None)
    _store(tmp_path, {"other": {"start": STORE_START, "stop": STORE_STOP}}, boot="missing")
    p = rest.roads(tmp_path, ON, w)
    assert p["brain"] is None and "cannot be told" in p["brain_note"]


def test_a_store_with_nothing_for_this_brain_gives_no_road_and_a_line(tmp_path):
    w = World(tmp_path, serving=("other-brain",))
    _store(tmp_path, WHOLE)
    p = rest.roads(tmp_path, ON, w)
    assert p["brain"] is None and "other-brain" in p["brain_note"]


def test_no_store_file_is_the_old_road_with_no_line_and_no_question_asked(tmp_path):
    w = World(tmp_path)
    b = rest.roads(tmp_path, ON, w)["brain"]
    assert b["start"]["argv"] == START and "roads_line" not in b and "source" in b
    assert w.serving_asked == 0


@pytest.mark.parametrize("val,reads", [("0", False), ("report", True), ("1", True)])
def test_the_swap_switch_decides_whether_the_store_is_read(tmp_path, val, reads):
    w = World(tmp_path)
    _store(tmp_path, WHOLE)
    b = rest.roads(tmp_path, dict(ON, CRISSA_BRAIN_SWAP_ROAD=val), w)["brain"]
    assert (b["source"] == "roads") is reads
    assert (w.serving_asked > 0) is reads


def test_the_store_off_is_the_old_road_byte_for_byte(tmp_path):
    off = dict(ON, CRISSA_BRAIN_SWAP_ROAD="0")
    before = json.dumps(rest.roads(tmp_path, off, World(tmp_path)), sort_keys=True)   # no store file yet
    _store(tmp_path, WHOLE)
    w = World(tmp_path)
    p = rest.roads(tmp_path, off, w)
    assert json.dumps(p, sort_keys=True) == before and w.serving_asked == 0
    assert rest.hover(p, "Crissa", "SDXL") == rest.hover(json.loads(before), "Crissa", "SDXL")
    assert "brain-roads" not in rest.hover(p, "Crissa", "SDXL")


def test_a_brain_that_is_not_answering_is_not_rested_even_with_a_pair(tmp_path):
    w = World(tmp_path)
    w.brain_up = False
    _store(tmp_path, WHOLE)
    p = rest.roads(tmp_path, ON, w)
    assert p["brain"] is None and "No brain answers" in p["brain_note"]


def test_the_hover_and_the_report_say_which_command_and_from_where(tmp_path):
    w = World(tmp_path)
    _store(tmp_path, WHOLE)
    p = rest.roads(tmp_path, ON, w)
    h = rest.hover(p, "Crissa", "SDXL")
    assert "bash /opt/brains/qwen4.sh stop" in h and "bash /opt/brains/qwen4.sh start" in h
    assert "brain-roads.json" in h
    assert "bash /opt/brains/qwen4.sh stop" in rest.report_words(p, "SDXL")


def test_a_press_walks_the_stored_pair_and_the_log_names_the_roads(tmp_path, monkeypatch):
    w = World(tmp_path)
    _store(tmp_path, WHOLE)
    base._rig(tmp_path, monkeypatch, world=w)
    got = rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=6.0)
    assert got["ok"] is True
    assert "brain stop: bash /opt/brains/qwen4.sh stop" in w.log
    assert "brain start: bash /opt/brains/qwen4.sh start" in w.log
    assert w.log.index("brain stop: bash /opt/brains/qwen4.sh stop") < w.log.index("draw sdxl")
    assert w.log.index("face start") < w.log.index("brain start: bash /opt/brains/qwen4.sh start")
    log = (tmp_path / "render" / "comfy.log").read_text()
    assert "stop brain by bash /opt/brains/qwen4.sh stop [roads]" in log
    assert "start brain by bash /opt/brains/qwen4.sh start [roads]" in log


def test_the_view_names_the_source(tmp_path, monkeypatch):
    w = World(tmp_path)
    _store(tmp_path, WHOLE)
    base._rig(tmp_path, monkeypatch, world=w)
    r = rp.view(tmp_path, env=ON, free=6.0, updates=[], engine_updates=[])["rest"]
    assert r["offer"] is True and r["brain_source"] == "roads"
    assert "bash /opt/brains/qwen4.sh stop" in r["hover"]


def test_the_store_is_only_read(tmp_path):
    w = World(tmp_path)
    _store(tmp_path, WHOLE)
    f = tmp_path / "brain-roads.json"
    before, mt = f.read_bytes(), f.stat().st_mtime_ns
    rest.roads(tmp_path, ON, w)
    assert f.read_bytes() == before and f.stat().st_mtime_ns == mt
    assert sorted(p.name for p in tmp_path.iterdir() if p.is_file()) == ["brain-roads.json", "brain-start.json"]


def test_no_pronoun_in_the_new_words(tmp_path):
    import re
    w = World(tmp_path, serving=None)
    _store(tmp_path, {"qwen4": {"start": STORE_START}})
    p = rest.roads(tmp_path, ON, w)
    text = rest.hover(p, "Crissa", "SDXL") + " " + p["brain_note"]
    assert not re.search(r"\b(her|she|hers)\b", text, re.I)
