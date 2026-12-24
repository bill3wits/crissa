"""The quiet wait is a dial, shipped at its floor (the User 2026-11-30: "exclude forced pause from metric. Maybe that can
be a CP setting if someone is less halting than me in live speech"; "i think we insert 2s. Let's put lowest possible with
dials"; "(with CP dials set to mins)").

The forced pause before her answer in a pack is talk.json `turn.final_s` (her mouth opens only after this much silence
since the ear last heard him; crissa_bridge/speculate.py). It ships at the dial's floor 1.0 s (was 2.0), the owner sets
it in the Control Panel (GET / POST /v1/quiet-wait, written to <state home>/talk.json), the bridge reads that file live,
CRISSA_DIALS_AT_MIN=1 holds every latency dial at its minimum, and each opening of her mouth's gate is logged
(`quiet_wait`) so a first-word number can be counted from the end of the forced pause.

No model, network, microphone or sound.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import crissa_home  # noqa: E402
import crissa_talk  # noqa: E402
from crissa_bridge import speculate  # noqa: E402
from crissa_ear import turn_end  # noqa: E402

ENV = ("CRISSA_EAR_SPECULATE", "CRISSA_SPEAK_GAP_S", "CRISSA_EAR_END_S", "CRISSA_TURN_FINAL_S", "CRISSA_DIALS_AT_MIN")


@pytest.fixture()
def pack(monkeypatch, tmp_path):
    """A pack with its state home in tmp_path (the bridge's talk.json there), no environment overrides."""
    monkeypatch.setattr(crissa_home, "is_house", lambda manifest=None: False)
    for k in ENV:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(speculate, "HOME", tmp_path)
    speculate.reset()
    speculate.finished()
    yield tmp_path
    speculate.finished()
    speculate.reset()


# ---- the default -----------------------------------------------------------------------------------------------------

def test_the_kit_ships_the_quiet_wait_at_his_walls_2s_above_the_dials_floor():   # no gap, 12-18: 2.0 shipped, 1.0 is still the floor
    d = crissa_talk.DIALS["quiet_wait"]
    assert (d["section"], d["key"]) == ("turn", "final_s")
    assert d["min"] == 1.0 and d["max"] == 3.0
    shipped = json.loads((ROOT / "config" / "crissa-talk.json").read_text(encoding="utf-8"))["turn"]["final_s"]
    assert shipped == crissa_talk.FALLBACK["turn"]["final_s"] == speculate.DEFAULTS["final_s"] == turn_end.DEFAULTS["final_s"] == 2.0
    assert d["min"] == speculate.FINAL_S_FLOOR == 1.0
    assert crissa_talk.load(home=Path("/nonexistent-home"), env={})["turn"]["final_s"] == 2.0


def test_the_wall_defaults_do_not_pin_the_quiet_wait():
    """The shipped env layer always beats the owner's talk.json, so a quiet wait there would freeze the dial."""
    env = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))["env"]
    for k in ("CRISSA_TURN_FINAL_S", "CRISSA_TURN_FINAL_S", "CRISSA_DIALS_AT_MIN"):
        assert k not in env


# ---- the dial's range and persistence ------------------------------------------------------------------------------

def test_the_dial_refuses_outside_its_range(tmp_path):
    for bad in (0.0, 0.5, 0.99, 3.01, 10, "x"):
        with pytest.raises(ValueError):
            crissa_talk.dial_set("quiet_wait", bad, tmp_path)
    with pytest.raises(ValueError):
        crissa_talk.validate({"turn": {"final_s": 0.4}})
    with pytest.raises(ValueError):
        crissa_talk.dial_set("no_such_dial", 1.5, tmp_path)
    assert not (tmp_path / "talk.json").exists()                       # nothing written by a refusal
    for good in (1.0, 2.0, 3.0):
        assert crissa_talk.validate({"turn": {"final_s": good}}) == {"turn": {"final_s": good}}


def test_the_dial_persists_in_talk_json_and_survives_a_restart(tmp_path):
    (tmp_path / "talk.json").write_text(json.dumps({"reply": {"max_tokens": 4096}}), encoding="utf-8")
    v = crissa_talk.dial_set("quiet_wait", 1.7, tmp_path)["quiet_wait"]
    assert v["value"] == 1.7 and v["set_by"] == "you" and v["shipped"] == 2.0
    on_disk = json.loads((tmp_path / "talk.json").read_text(encoding="utf-8"))
    assert on_disk["turn"] == {"final_s": 1.7} and on_disk["reply"] == {"max_tokens": 4096}   # nothing else touched
    assert crissa_talk.load(home=tmp_path, env={})["turn"]["final_s"] == 1.7                  # a fresh read: a restart
    assert crissa_talk.dial_view(tmp_path, env={})["quiet_wait"]["value"] == 1.7


def test_dials_to_min_and_the_at_min_switch(tmp_path):
    crissa_talk.dial_set("quiet_wait", 2.6, tmp_path)
    assert crissa_talk.dials_to_min(tmp_path)["quiet_wait"]["value"] == 1.0
    assert json.loads((tmp_path / "talk.json").read_text(encoding="utf-8"))["turn"]["final_s"] == 1.0
    crissa_talk.dial_set("quiet_wait", 2.6, tmp_path)
    env = {"CRISSA_DIALS_AT_MIN": "1", "CRISSA_TURN_FINAL_S": "2.2"}
    assert crissa_talk.load(home=tmp_path, env=env)["turn"]["final_s"] == 1.0
    assert crissa_talk.dial_view(tmp_path, env=env)["quiet_wait"]["set_by"] == "at minimum"
    assert crissa_talk.dial_view(tmp_path, env={"CRISSA_TURN_FINAL_S": "2.2"})["quiet_wait"]["set_by"] == "environment"


# ---- the bridge reads it ---------------------------------------------------------------------------------------------

def test_the_bridge_reads_the_dial_live(pack, monkeypatch):
    home = pack
    assert speculate.on() is True and speculate.final_s() == 2.0                # the shipped default (his Wall's 2.0)
    crissa_talk.dial_set("quiet_wait", 2.4, home)
    assert speculate.final_s() == 2.4                                          # re-read on the file's change, no restart
    st = {"in_utterance": False, "decoding": False, "speech_at": time.time() - 1.5}
    assert speculate.held(status=st) is True                                   # 1.5 s of quiet < 2.4: still his turn
    crissa_talk.dial_set("quiet_wait", 1.0, home)
    assert speculate.final_s() == 1.0 and speculate.held(status=st) is False   # 1.5 s >= 1.0: final
    crissa_talk.dial_set("quiet_wait", 3.0, home)
    monkeypatch.setenv("CRISSA_DIALS_AT_MIN", "1")
    assert speculate.final_s() == 1.0                                          # the record test's minimum dials


def test_the_gate_logs_the_end_of_the_quiet_wait(pack, monkeypatch):
    from crissa_bridge import ear_bridge as eb
    logged = []
    monkeypatch.setattr(eb, "_log", lambda ev: logged.append(dict(ev)))
    monkeypatch.setattr(eb, "_last_user_speech", time.time() - 3.0)
    monkeypatch.setattr(speculate, "ear_status", lambda: {"in_utterance": False, "decoding": False,
                                                          "speech_at": time.time() - 3.0})
    tok = eb._cancel_token
    speculate.begin("hello there", {}, tok)
    speculate.after_poll({"in_utterance": False, "decoding": False, "speech_at": time.time() - 3.0})
    assert eb._wait_speak_quiet(tok) is True
    q = [e for e in logged if e.get("event") == "quiet_wait"]
    assert len(q) == 1
    e = q[0]
    assert e["final_s"] == 2.0 and e["gap_s"] == 0.3 and e["speculate"] is True
    assert e["t_open"] >= e["t_call"] and e["speech_at"] > 0 and 2.5 <= e["forced_s"] <= 4.0
    monkeypatch.setattr(eb, "QUIET_WAIT_LOG", False)
    speculate.finished()
    tok = eb._cancel_token
    speculate.begin("again", {}, tok)
    speculate.after_poll({"in_utterance": False, "decoding": False, "speech_at": time.time() - 3.0})
    assert eb._wait_speak_quiet(tok) is True
    assert len([e for e in logged if e.get("event") == "quiet_wait"]) == 1   # the kill: no record, same gate


# ---- the Control Panel's route --------------------------------------------------------------------------------------

def _panel(tmp_path):
    spec = importlib.util.spec_from_file_location("crissa_panel_qw", ROOT / "scripts" / "crissa-panel-server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.CFG["_state"] = str(tmp_path)
    return mod


def test_the_panel_route_shows_sets_and_refuses(tmp_path, monkeypatch):
    for k in ENV:
        monkeypatch.delenv(k, raising=False)
    P = _panel(tmp_path)
    v = P.quiet_wait_view()
    assert v["ok"] and v["value"] == 2.0 and v["min"] == 1.0 and v["max"] == 3.0 and v["set_by"] == "shipped"
    assert "after you stop talking" in v["help"] and "still thinking" in v["help"]
    code, out = P.quiet_wait_set({"value": 2.2})
    assert code == 200 and out["ok"] and out["value"] == 2.2 and out["set_by"] == "you"
    assert json.loads((tmp_path / "talk.json").read_text(encoding="utf-8"))["turn"]["final_s"] == 2.2
    code, out = P.quiet_wait_set({"value": 0.5})
    assert code == 400 and out["ok"] is False and out["value"] == 2.2                # refused, the old value kept
    code, out = P.quiet_wait_set({"min": True})
    assert code == 200 and out["value"] == 1.0
    assert P.audit_target("/v1/quiet-wait", {"value": 1.5}) == "quiet_wait=1.5"
    assert P.panel_gate_name("/v1/quiet-wait", {"value": 1.5}) == "panel_v1_quiet-wait"   # a setting: gated by face


def test_the_panel_page_carries_the_dial_in_ears_and_mouth():
    html = (ROOT / "display" / "crissa-panel.html").read_text(encoding="utf-8")
    ears = html[html.index('<div class="lane" id="ears">'):html.index('<div class="lane" id="security">')]
    assert 'id="qwDial"' in ears and 'type="range"' in ears and 'min="1" max="3"' in ears
    assert "How long the agent waits after you stop talking before answering" in ears
    assert '"/v1/quiet-wait"' in html
    drive = (ROOT / "scripts" / "panel-drive.py").read_text(encoding="utf-8")
    assert '"quiet"' in drive and "lib/crissa_talk.py" in drive
