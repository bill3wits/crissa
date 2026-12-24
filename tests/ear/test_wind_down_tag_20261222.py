"""b30 12-22: the bridge's wind-down pause TELLS THE EAR which episode it paused for (barge.Probe.tag, EarLoop.tag_episode,
POST /v1/ear/hold). Fakes only: no sound, no ports, no model."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
from crissa_ear import barge as EB  # noqa: E402

HER = "Sure. The weather tomorrow looks mild in the morning, with clouds building after lunch."


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    monkeypatch.setattr(EB, "HOME", tmp_path / "home")
    EB.reset_settings()
    yield tmp_path / "home"
    EB.reset_settings()


def _probe(told):
    return EB.Probe(look=lambda pcm, sr: {"text": "", "ms": 1.0}, judge=lambda text, t0, t1: EB.judge_words(text, HER),
                    tell=lambda body, timeout=None: told.append(dict(body)) or {"ok": True})


def _rows(home):
    p = home / "logs" / "barge.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def test_a_voice_already_going_is_tagged_and_stops_its_looks(home, monkeypatch):
    monkeypatch.setenv("CRISSA_MIC_HOLD_LOOK_GATE", "0")
    told = []
    p = _probe(told)
    eid = p.begin(now=time.time() - 1.2)               # the episode is 1.2 s old
    assert p.wants(eid) and not p.fired(eid)
    got = p.tag(eid, "wind_down", onset_ts=time.time() - 1.2)
    assert got == {"ok": True, "how": "live"}
    assert p.fired(eid)                                # the decode will carry barge_id (ear_loop reads fired())
    assert not p.wants(eid)                            # no more looks
    assert p.offer(eid, np.zeros(9600, np.float32), 16000, 1.0, 1.6) is False
    assert told == []                                  # its end is told when its decode finishes, not before
    p.tell_end(eid, {"text": "I think they just caught the ship."})
    time.sleep(0.1)
    ends = [b for b in told if b.get("phase") == "end"]
    assert len(ends) == 1 and ends[0]["turn"] is True and ends[0]["id"] == eid
    assert ends[0]["cut_why"] == "wind_down"
    assert [r["why"] for r in _rows(home) if r.get("event") == "mic_hold"] == ["wind_down"]


def test_with_the_report_gate_on_the_looks_go_on_but_never_cut_her(home):
    """The look gate's REPORT looks (default) go on for a held episode as for a first-frame hold; none can cut her."""
    told = []
    p = EB.Probe(look=lambda pcm, sr: {"text": "stop", "ms": 1.0}, judge=lambda text, t0, t1: EB.judge_words(text, HER),
                 tell=lambda body, timeout=None: told.append(dict(body)) or {"ok": True})
    eid = p.begin()
    assert p.tag(eid, "wind_down")["ok"]
    p.offer(eid, np.zeros(9600, np.float32), 16000, 1.0, 1.6)
    assert p.idle()
    assert [b for b in told if b.get("phase") == "cut"] == [] and p.fired(eid)


def test_an_episode_that_already_ended_idle_is_told_no_utterance_once(home):
    told = []
    p = _probe(told)
    eid = p.begin()
    p.end(eid, "idle")                                  # a cough: no utterance opened
    assert [b for b in told if b.get("phase") == "end"] == []        # not fired yet: nothing told
    assert p.tag(eid, "wind_down") == {"ok": True, "how": "idle"}
    time.sleep(0.1)
    ends = [b for b in told if b.get("phase") == "end"]
    assert len(ends) == 1 and ends[0]["turn"] is False and ends[0]["why"] == "no_utterance"
    assert p.tag(eid, "wind_down") == {"ok": True, "how": "fired already"}      # asked twice: still one end
    time.sleep(0.05)
    assert len([b for b in told if b.get("phase") == "end"]) == 1


def test_an_unknown_id_changes_nothing(home):
    told = []
    p = _probe(told)
    eid = p.begin()
    for bad in ("nope", "", None):
        got = p.tag(bad, "wind_down")
        assert got["ok"] is False and got["how"] == "unknown"
    assert not p.fired(eid) and p.wants(eid)
    assert told == [] and p.stats.get("holds", 0) == 0


def test_a_decode_that_already_went_by_is_refused_so_the_bridge_resumes(home):
    told = []
    p = _probe(told)
    eid = p.begin()
    p.end(eid, "decode")
    p.mark_decoding(eid)                                # ear_loop marks it at the fired() check
    got = p.tag(eid, "wind_down")
    assert got["ok"] is False and got["how"] == "decode_passed"
    assert not p.fired(eid)


def test_an_episode_ended_for_decode_but_not_yet_checked_is_still_tagged(home):
    told = []
    p = _probe(told)
    eid = p.begin()
    p.end(eid, "decode")
    assert p.tag(eid, "wind_down") == {"ok": True, "how": "live"} and p.fired(eid)


# ---- the channel: the loop, the server, and where the decode marks itself
def test_the_channel_is_wired_in_the_loop_and_the_server():
    loop = (ROOT / "modules/ear/crissa_ear/ear_loop.py").read_text()
    assert "def tag_episode" in loop and "probe.tag(" in loop
    i = loop.index("self._probe.mark_decoding(_eid)")   # (guarded by hasattr: stand-in probes)
    assert i < loop.index("self._probe.settle(_eid)", i) and loop.index("self._probe.settle(_eid)", i) - i < 400
    srv = (ROOT / "modules/ear/crissa_ear/server.py").read_text()
    assert '"/v1/ear/hold"' in srv and "get_ear_loop().tag_episode(" in srv


def test_the_loop_answers_unknown_with_no_probe():
    from crissa_ear.ear_loop import EarLoop

    lp = EarLoop.__new__(EarLoop)
    lp._probe = None
    assert lp.tag_episode("x")["ok"] is False
    lp._probe = _probe([])
    assert lp.tag_episode("x", "wind_down", None)["how"] == "unknown"
