"""(b26 2026-12-05, E5: the end-to-end arm 3, load dropped mid-reply) A QUEUED PIECE OPENS ON TIME, AND A LATE OPEN JOINS.
drawn-ahead-twin arm-v2-drop: p5 announced for t0 ...328.021, the line before it (p4) ended ...327.25; the slot opened p5 only at
...332.004 (the first frame the player asked it anything) and, with no fetch back yet, left the whole piece to the tiles 0.25 s
later ("picture late ... 4.20 s") though the service held 10 s of its pictures.
(a) HOUSE_FLASHHEAD_OPEN_TICK: Live.tick(now) opens a pending announced line, called by the player every frame and every poll.
(b) HOUSE_FLASHHEAD_LATE_JOIN: the first-fetch wait of a line counts from the moment it OPENED when that is later than its t0.
Model-free: a fake service and a fake clock, the slot built as the player builds it."""
from __future__ import annotations

import json

import numpy as np
import pytest

import flashhead_live as FL
from test_flashhead_live_20261124 import FakeService, FRAME, MOUTH, _library

T0P4, END4, T0P5 = 1000.0, 1004.0, 1004.8


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def _slot(monkeypatch, tmp_path, tick, join, n=300):
    for k, v in (("HOUSE_FLASHHEAD_ANNOUNCE", "1"), ("HOUSE_FLASHHEAD_LINE_BY_NAME", "1"),
                 ("HOUSE_FLASHHEAD_OPEN_TICK", "1" if tick else "0"), ("HOUSE_FLASHHEAD_LATE_JOIN", "1" if join else "0"),
                 ("HOUSE_FLASHHEAD_TAKEOVER_AFTER_FETCH", "1")):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("HOUSE_FLASHHEAD_TAIL_SHOWN", raising=False)
    clock = Clock(T0P4 - 1.0)
    svc = FakeService(n_pictures=n)
    live = FL.Live(library=_library(tmp_path), transport=svc, start=False, clock=clock)
    live.announce("p4", T0P4, end=END4)
    live.announce("p5", T0P5, end=T0P5 + 12.0)
    assert live._ann_pending is not None
    return live, clock, svc


def _player_frames(live, clock, t_from, t_to, tick, step=0.04):
    """The player's own road on an unpaintable stretch (a flourish): its gate asks in_line first; only a tick reaches the slot."""
    t = t_from
    while t <= t_to:
        clock.t = t
        if tick:
            live.tick(t)
        if live.in_line(t):
            live.paint(FRAME, MOUTH, t)
        t += step


def test_a_pending_announced_line_opens_at_its_t0_on_frames_that_never_paint(monkeypatch, tmp_path):
    live, clock, svc = _slot(monkeypatch, tmp_path, tick=True, join=False)
    _player_frames(live, clock, T0P4, T0P5 + 0.1, tick=True)
    assert live._line == "p5" and live._ann == "p5"


def test_without_the_tick_the_piece_waits_for_a_paintable_frame(monkeypatch, tmp_path):
    live, clock, svc = _slot(monkeypatch, tmp_path, tick=False, join=False)
    _player_frames(live, clock, T0P4, T0P5 + 4.0, tick=False)
    assert live._line == "p4"                                  # the arm-v2-drop fault: nothing opened it in 4 s


def test_the_tick_is_dark_off_and_does_nothing_without_a_pending_line(monkeypatch, tmp_path):
    live, clock, svc = _slot(monkeypatch, tmp_path, tick=False, join=False)
    clock.t = T0P5 + 1.0
    live.tick(clock.t)
    assert live._line == "p4"                                  # switch off = today
    monkeypatch.setenv("HOUSE_FLASHHEAD_OPEN_TICK", "1")
    live.tick(T0P5 - 0.1)
    assert live._line == "p4"                                  # not yet its t0
    live.tick(T0P5 + 1.0)
    assert live._line == "p5"
    live.tick(T0P5 + 2.0)                                      # nothing pending: harmless
    assert live._line == "p5"


def _late_open(monkeypatch, tmp_path, join):
    live, clock, svc = _slot(monkeypatch, tmp_path, tick=False, join=join)
    clock.t = T0P5 + 4.2                                       # opened 4.2 s after its t0, as in the arm
    live.feed([], 24000)
    assert live._line == "p5"
    out, why = live.paint(FRAME, MOUTH, clock.t)               # the first ask: nothing fetched yet
    clock.t += 0.30
    out2, why2 = live.paint(FRAME, MOUTH, clock.t)             # 0.3 s later (the arm: 0.25 s), still nothing fetched
    return live, clock, svc, why2


def test_a_late_open_with_pictures_at_the_service_is_not_left_before_its_first_fetch(monkeypatch, tmp_path):
    live, clock, svc, why2 = _late_open(monkeypatch, tmp_path, join=True)
    assert live._ln == "waiting", why2
    live.pump()                                                # the fetch comes back: 10 s of pictures
    out, why = live.paint(FRAME, MOUTH, clock.t + 0.02)
    assert why == "" and live._ln == "drawn"                   # it joins at the line's current time (k = 4.5 s * 25)


def test_the_same_late_open_without_the_switch_is_left_to_the_tiles(monkeypatch, tmp_path):
    live, clock, svc, why2 = _late_open(monkeypatch, tmp_path, join=False)
    assert live._ln == "left" and "started too late" in why2


def test_a_late_open_with_nothing_to_show_is_still_left(monkeypatch, tmp_path):
    live, clock, svc = _slot(monkeypatch, tmp_path, tick=False, join=True, n=0)
    clock.t = T0P5 + 4.2
    live.feed([], 24000)
    live.paint(FRAME, MOUTH, clock.t)
    live.pump()                                                # the fetch is back, with nothing
    clock.t += 0.30
    live.paint(FRAME, MOUTH, clock.t)                          # the first ask after the empty answer
    clock.t += FL.TAKEOVER_S + 0.05
    live.paint(FRAME, MOUTH, clock.t)
    assert live._ln == "left"


def test_a_silent_service_still_leaves_a_late_open_after_the_fetch_window(monkeypatch, tmp_path):
    live, clock, svc = _slot(monkeypatch, tmp_path, tick=False, join=True)
    svc.down = True
    clock.t = T0P5 + 4.2
    live.feed([], 24000)
    live.paint(FRAME, MOUTH, clock.t)
    clock.t += FL.TAKEOVER_FETCH_S + 0.05
    live.paint(FRAME, MOUTH, clock.t)                          # first ask is set now (window over, no answer)
    clock.t += FL.TAKEOVER_S + 0.05
    live.paint(FRAME, MOUTH, clock.t)
    assert live._ln == "left"


def test_the_conductor_ticks_the_slot_on_every_frame_and_every_poll():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "scripts" / "house-conductor.py").read_text()
    assert "def _flashhead_tick(" in src
    assert src.count("_flashhead_tick()") >= 2                  # the mouth poller and the frame entry
