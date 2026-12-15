"""15 Dec, his words: 'i can't drag logs while printing' ... 'allow it to generate in background if scroll paused or moved
below the line' ... 'maybe double click brings to live?' ... 'or 5 sec timeout?'. The scroll-state rule, no real glass."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import wall_qt_say as say  # noqa: E402

SPEED = 20.0


def _full(n=200, t0=1000.0):
    """A FULL history (HIST lines), the log printing."""
    L = say.LogHold()
    L.box = (0, 0, 500, 1000)
    L.keep([{"who": "you", "text": "line %d" % i, "at": t0 - (n - i) * 1.0, "ts": t0, "cls": "user"} for i in range(n)])
    return L


def _print(L, k, t):
    L.keep([{"who": "you", "text": "new %d" % k, "at": t, "ts": t, "cls": "user"}])


def test_full_log_printing_does_not_move_a_held_view():
    L = _full()
    L.press(10, 500, now=1000.0)
    L.view(SPEED)
    L.drag(10, 800, now=1000.05)                     # he drags the view back 300 px
    L.release(10, 800, now=1000.2)
    before, reach = L.offset, None
    first = [x["text"] for x in L.view(SPEED)[0]][-3:]
    for k in range(40):                              # 40 lines print into a log that is already FULL (each evicts the oldest)
        _print(L, k, 1000.3 + k * 0.1)
        L.tick(1000.3 + k * 0.1, 0.1)
        v = L.view(SPEED)
        assert v is not None and L.offset == before
    assert [x["text"] for x in L.view(SPEED)[0]][-3:] == first      # the same lines in view: printing went on below
    assert L.new_below() == 40


def test_the_held_reach_is_not_shortened_by_what_prints():
    L = _full()
    L.press(10, 500, now=1000.0)
    L.view(SPEED)
    reach = L.max_px
    for k in range(60):
        _print(L, k, 1000.1 + k * 0.1)
        L.view(SPEED)
    assert L.max_px == reach


def test_a_drag_while_printing_always_moves_the_view():
    L = _full()
    L.press(10, 500, now=1000.0)
    L.view(SPEED)
    L.release(10, 500, now=1000.05)
    for k in range(10):
        _print(L, k, 1000.1 + k * 0.1)
    L.press(10, 500, now=1001.5)                     # (a press well after the first: a drag, not a double click)
    assert L.drag(10, 560, now=1001.55) and L.offset == 60.0
    _print(L, 99, 1001.6)
    assert L.drag(10, 620, now=1001.65) and L.offset == 120.0


def test_a_double_click_returns_to_live_and_follows_again():
    L = _full()
    L.press(10, 500, now=1000.0); L.release(10, 500, now=1000.03)
    L.view(SPEED)
    L.drag(10, 600, now=1000.1) if False else None
    L.offset = 200.0                                  # scrolled back
    L.press(10, 500, now=1000.2)                      # the second press within DOUBLE_S
    assert not L.frozen and L.view(SPEED) is None and L.offset == 0.0 and L.snap is None
    L.release(10, 500, now=1000.23)
    assert not L.frozen                               # the release did not freeze it again


def test_a_slow_second_click_is_not_a_double_click():
    L = _full()
    L.press(10, 500, now=1000.0); L.release(10, 500, now=1000.03)
    L.press(10, 500, now=1000.0 + say.DOUBLE_S + 0.5)
    L.release(10, 500, now=1000.6 + say.DOUBLE_S)     # (a plain second click ends it as before)
    assert not L.frozen


def test_five_seconds_untouched_glides_back_to_the_tail_by_itself():
    L = _full()
    L.press(10, 500, now=1000.0); L.view(SPEED)
    L.drag(10, 900, now=1000.05); L.release(10, 900, now=1000.2)
    L.v = 0.0
    off = L.offset
    t = 1000.2 + 4.9
    L.tick(t, 0.1)
    assert L.frozen and L.offset == off and not L.gliding            # under 5 s: held
    t += 0.2
    L.tick(t, 0.1)                                                   # past 5 s: it starts to glide, not a jump
    assert L.gliding and 0 < L.offset < off
    for _ in range(80):
        t += 0.1
        L.tick(t, 0.1)
    assert not L.frozen and L.offset == 0.0 and L.view(SPEED) is None


def test_a_touch_restarts_the_five_seconds_and_a_held_drag_is_never_glided():
    L = _full()
    L.press(10, 500, now=1000.0); L.view(SPEED)
    L.drag(10, 700, now=1000.05); L.release(10, 700, now=1000.2); L.v = 0.0
    assert L.wheel(10, 500, True, now=1004.0)                         # a wheel at 4 s restarts the timer
    L.tick(1008.0, 0.1)
    assert L.frozen and not L.gliding
    L.press(10, 500, now=1020.0)                                      # a press that is still held (no release)
    L.tick(1026.0, 0.1)
    assert L.frozen and not L.gliding and L.drag_y is not None        # never while he holds it


def test_the_dial_and_its_off_value():
    assert say.return_s({}) == 5.0 and say.return_s({"HOUSE_WALL_QT_LOG_RETURN_S": "0"}) == 0.0
    assert say.return_s({"HOUSE_WALL_QT_LOG_RETURN_S": "x"}) == 5.0
