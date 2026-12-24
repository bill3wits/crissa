"""(b30 SENTENCE START CLIP, 12-19) the five starts of the 12:28-12:32 take, as rows. A held piece that sits on her listening film
(the stare) gets ONE more silent clip, up to the mode's limit; off (HOUSE_SPEAK_SENTENCE_START_CLIP=0) = today."""
from __future__ import annotations

import importlib.util
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_h = importlib.util.spec_from_file_location("house_speak_ss_clip", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_h)
_h.loader.exec_module(hs)


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def _world(monkeypatch, limit=3, mode="silent", clips=("v2-pause-sip", "v2-stall-sip", "v2-pause-fist")):
    posted = []
    seq = list(clips)

    def post(body):
        posted.append(body)
        if not seq:
            return {"played": None, "why": "she is on the air"}
        return {"played": seq.pop(0), "lands_at": 1000.0 + 3.0 + 100 * len(posted), "key": "k"}

    monkeypatch.setattr(hs, "_stall_post", post)
    monkeypatch.setattr(hs, "pauses_mode", lambda: mode)
    monkeypatch.setattr(hs, "stall_land_on", lambda: True)
    monkeypatch.setattr(hs, "_ss_limit", lambda: limit)
    monkeypatch.setattr(hs, "_follow_glass", lambda *a, **k: None)
    monkeypatch.setattr(hs, "_way_down_recue", lambda *a, **k: False)
    hs._LINE.clear()
    return posted


def _prep(**kw):
    p = types.SimpleNamespace(line="r98700-0-p1", hold_due_s=2.0, hold_wait_s=2.0, hold_over_cap_s=0.0, _stall_asked=True)
    for k, v in kw.items():
        setattr(p, k, v)
    return p


# the five starts (player.log / flashhead.log 12:28:50-12:32:00): (name, what covered it, forecast left at the stare, real stare)
def test_r98700_0_p1_first_clip_ended_then_stare(monkeypatch):
    posted = _world(monkeypatch)
    c = Clock()
    p = _prep(_stall_land={"posted": False, "clip_lands": 1000.0 - 1.0, "played_at": 996.0})
    hs._LINE["stall_played"] = "v2-pause-sip-quick"
    c.t = 1000.0                                   # 1.0 s after the clip ended, 1.7 s of pictures still to come
    p.hold_due_s = 1.7
    assert hs._sentence_start_tick(p, 995.0, 0.0, 1.12, c) is True
    assert posted[0]["chain"]["n"] == 2 and posted[0]["chain"]["avoid"] == ["v2-pause-sip-quick"]
    assert p._fill["ss"] and hs._LINE["ss_clips"][0]["clip"] == "v2-pause-sip"


def test_r98700_1_p3_hold_over_cap_is_the_late_safety(monkeypatch):
    posted = _world(monkeypatch)
    c = Clock()
    p = _prep(line="r98700-1-p3", hold_due_s=None, hold_wait_s=None, hold_over_cap_s=0.4, _stall_asked=True,
              _fill={"played": ["v2-pause-hold"], "clips": [], "lands": None, "landed_at": 999.9, "skip": "two clips in a row",
                     "next_try": 0.0, "t0": 995.0})
    assert hs._sentence_start_tick(p, 995.0, 0.0, 1.12, c) is True
    assert posted and posted[0]["chain"]["n"] == 2


def test_r98700_7_p2_forecast_under_rung1_then_real_stare(monkeypatch):
    posted = _world(monkeypatch)
    c = Clock()
    f = {"played": [], "clips": [], "lands": None, "landed_at": None, "skip": "rung 1: a 1.35 s wait: no clip, her loop",
         "next_try": 0.0, "t0": 998.0}
    p = _prep(line="r98700-7-p2", _fill=f, hold_due_s=1.4)
    c.t = 998.5                                    # stare 0.5 s: too early
    assert hs._sentence_start_tick(p, 998.0, 0.0, 1.12, c) is False and not posted
    c.t = 999.0                                    # stare 1.0 s, forecast says 1.4 s more
    assert hs._sentence_start_tick(p, 998.0, 0.0, 1.12, c) is True and posted


def test_r98700_8_p1_stall_alone_ran_short(monkeypatch):
    posted = _world(monkeypatch)
    c = Clock()
    p = _prep(line="r98700-8-p1", hold_due_s=1.5, _stall_land={"posted": False, "clip_lands": 998.0})
    hs._LINE["stall_played"] = "v2-stall-smile"
    c.t = 999.0
    assert hs._sentence_start_tick(p, 994.0, 0.0, 1.12, c) is True
    assert posted[0]["chain"]["avoid"] == ["v2-stall-smile"]


def test_r98700_8_p2_valve_time_up_before_pictures(monkeypatch):
    posted = _world(monkeypatch)
    c = Clock()
    f = {"played": ["v2-pause-sip-quick"], "clips": [], "lands": None, "landed_at": None, "skip": None, "next_try": 0.0,
         "t0": 980.0, "valve": {"act": "hold"}, "valve_done": "the hold's time is up (12.4 s)"}
    p = _prep(line="r98700-8-p2", _fill=f, hold_due_s=1.5, _stall_land={"posted": False})
    c.t = 993.5                                      # the valve's 12.4 s are up and the stare has begun (13.5 s into the hold)
    assert hs._sentence_start_tick(p, 980.0, 0.0, 1.12, c) is True


def test_no_clip_is_started_past_the_fills_own_time_cap(monkeypatch):
    """(the foreman, 12-19) the 12-05 rule holds on this road too: no clip started past HOUSE_SPEAK_INREPLY_FILL_MAX_S (20) of the hold."""
    posted = _world(monkeypatch)
    c = Clock()
    f = {"played": ["v2-pause-sip-quick"], "clips": [], "lands": None, "landed_at": None, "skip": None, "next_try": 0.0,
         "t0": 980.0, "valve": {"act": "hold"}, "valve_done": "the hold's time is up (12.4 s)"}
    p = _prep(line="late", _fill=f, hold_due_s=1.5, _stall_land={"posted": False})
    c.t = 1000.0                                     # 20 s into the hold
    assert hs._sentence_start_tick(p, 980.0, 0.0, 1.12, c) is False and not posted
    assert "cap" in hs._LINE["ss_why"]


def test_valve_hold_still_on_is_not_touched(monkeypatch):
    posted = _world(monkeypatch)
    f = {"played": ["a"], "clips": [], "lands": None, "landed_at": None, "skip": None, "next_try": 0.0, "t0": 990.0,
         "valve": {"act": "hold"}}
    assert hs._sentence_start_tick(_prep(_fill=f, hold_due_s=5.0), 990.0, 0.0, 1.12, Clock()) is False and not posted


def test_in_reply_tick_owns_its_wait_while_not_skipped(monkeypatch):
    posted = _world(monkeypatch)
    f = {"played": [], "clips": [], "lands": None, "landed_at": None, "skip": None, "next_try": 0.0, "t0": 990.0}
    assert hs._sentence_start_tick(_prep(_fill=f, hold_due_s=5.0), 990.0, 0.0, 1.12, Clock()) is False and not posted


def test_clip_in_flight_is_never_stacked(monkeypatch):
    posted = _world(monkeypatch)
    f = {"played": ["a"], "clips": [], "lands": 1002.0, "landed_at": None, "skip": "x", "next_try": 0.0, "t0": 990.0}
    assert hs._sentence_start_tick(_prep(_fill=f, hold_over_cap_s=1.0), 990.0, 0.0, 1.12, Clock()) is False and not posted


def test_the_mode_limit_stops_the_chain(monkeypatch):
    posted = _world(monkeypatch, limit=1)
    p = _prep(_stall_land={"posted": False, "clip_lands": 990.0}, hold_over_cap_s=1.0)
    hs._LINE["stall_played"] = "v2-stall-smile"
    assert hs._sentence_start_tick(p, 985.0, 0.0, 1.12, Clock()) is False and not posted
    assert "limit" in hs._LINE["ss_why"]


def test_chain_up_to_three_then_no_fourth(monkeypatch):
    posted = _world(monkeypatch, limit=3)
    c = Clock()
    p = _prep(_stall_land={"posted": False, "clip_lands": 990.0}, hold_due_s=3.0)
    hs._LINE["stall_played"] = "v2-stall-smile"
    n = 0
    for i in range(6):
        c.t = 993.0 + 4 * i                      # 8, 12, 16 s into the hold: inside the fill's 20 s cap (later steps are past it)
        if p.__dict__.get("_fill"):
            p._fill["lands"] = None
            p._fill["landed_at"] = c.t - 1.5
            p._ss["next_try"] = 0.0
        n += bool(hs._sentence_start_tick(p, 985.0, 0.0, 1.12, c))
    assert n == 2 and len(posted) == 2           # the stall clip + 2 = 3 in a row


def test_a_fast_mode_of_one_clip_gets_none_extra_when_it_already_played(monkeypatch):
    posted = _world(monkeypatch, limit=1)
    p = _prep(_fill={"played": ["a"], "clips": [], "lands": None, "landed_at": 990.0, "skip": "two clips", "next_try": 0.0, "t0": 985.0},
              hold_over_cap_s=2.0)
    assert hs._sentence_start_tick(p, 985.0, 0.0, 1.12, Clock()) is False


def test_no_stall_asked_yet_leaves_the_first_ask_alone(monkeypatch):
    posted = _world(monkeypatch)
    p = _prep(_stall_asked=False, hold_over_cap_s=2.0)
    assert hs._sentence_start_tick(p, 990.0, 0.0, 1.12, Clock()) is False and not posted


def test_spoken_pauses_are_not_silent_fill(monkeypatch):
    posted = _world(monkeypatch, mode="spoken")
    p = _prep(_stall_land={"posted": False, "clip_lands": 990.0}, hold_over_cap_s=2.0)
    assert hs._sentence_start_tick(p, 985.0, 0.0, 1.12, Clock()) is False and not posted


def test_refused_is_retried_later_and_gives_up(monkeypatch):
    posted = _world(monkeypatch, clips=())
    c = Clock()
    p = _prep(_stall_land={"posted": False, "clip_lands": 990.0}, hold_over_cap_s=2.0)
    for i in range(6):
        c.t = 992.0 + 2 * i                      # 7 to 17 s into the hold: retries inside the fill's 20 s cap
        hs._sentence_start_tick(p, 985.0, 0.0, 1.12, c)
    assert len(posted) == 4 and p._ss["done"]


def test_switch_off_is_today(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_SENTENCE_START_CLIP", "0")
    assert hs.sentence_start_clip_on() is False
    monkeypatch.delenv("HOUSE_SPEAK_SENTENCE_START_CLIP")
    assert hs.sentence_start_clip_on() is True


def test_switch_off_wait_drawn_never_calls_the_tick(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_SENTENCE_START_CLIP", "0")
    called = []
    monkeypatch.setattr(hs, "_sentence_start_tick", lambda *a, **k: called.append(1))
    monkeypatch.setattr(hs, "stall_post_on", lambda: True)
    monkeypatch.setattr(hs, "relief_valve_on", lambda: False)
    monkeypatch.setattr(hs, "inreply_fill_on", lambda: False)
    monkeypatch.setattr(hs, "brain_busy", lambda: 0)
    monkeypatch.setattr(hs, "pose_long_chunks", lambda: 1)
    t = {"v": 0.0}
    clock = lambda: t["v"]                                          # noqa: E731
    prep = types.SimpleNamespace(refused="", shown_s=lambda: 5.0, declined="", hold_s=0.0)
    hs._LINE.clear()
    hs._wait_drawn(prep, cap_s=1.0, clock=clock, sleep=lambda s: None)
    assert not called
