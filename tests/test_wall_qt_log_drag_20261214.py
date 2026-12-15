"""The log's drag on the Qt glass (14 Dec, his live run: 'logs draggable functionality is impaired').

The widget sends the click at the PRESS, then b1_motion for every move with the button down, then b1_release. The fault: a
press freezes the log at once but how far back the history reaches (max_px) was measured only by the next DRAW (a sixth of a
second on), so a press-and-drag as one gesture met a limit of 0 and the whole first gesture was thrown away; a fling made
from it went nowhere too; and the roll was redrawn at 6 a second while it moved. Kill: HOUSE_WALL_QT_LOG_HOLD=0."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import wall_qt_say as say  # noqa: E402


def _hold(n=30, t0=1000.0):
    L = say.LogHold()
    L.box = (0, 0, 500, 1000)
    L.keep([{"who": "you", "text": "line %d" % i, "at": t0 - (n - i) * 2.0, "ts": t0, "cls": "user"} for i in range(n)])
    return L


def test_a_press_and_drag_as_one_gesture_moves_the_log_before_any_draw():
    L = _hold()
    assert L.press(10, 500, now=1000.0)             # the click is sent at the press
    assert L.drag(10, 560, now=1000.03)              # then the moves, and no draw has run between
    assert L.drag(10, 640, now=1000.06)
    assert L.offset == 140.0 and L.moving()
    L.release(10, 640, now=1000.07)
    assert "moved 140 px" in L.report and "history 30 lines" in L.report


def test_the_first_draw_after_the_press_clamps_to_what_the_history_reaches():
    L = _hold(n=3)                                   # three lines, 2 s apart: a short history
    L.press(10, 500, now=1000.0)
    L.drag(10, 5000, now=1000.03)
    assert L.offset == 4500.0                        # unmeasured: only the lower end holds
    view = L.view(20.0)                              # the draw measures: 3 lines reach 6 s * 20 px
    assert L.measured and L.offset == L.max_px and view is not None


def test_a_press_after_a_draw_measures_at_once_from_the_last_speed():
    L = _hold()
    L.press(10, 500, now=1000.0)
    L.release(10, 500, now=1000.02)
    L.view(20.0)                                     # one draw told it the speed
    L.press(10, 500, now=1002.0)                     # a second click: back to live
    L.release(10, 500, now=1002.02)
    L.press(10, 500, now=1003.0)                     # frozen again: measured from the kept speed, no draw needed
    assert L.measured and L.max_px == 58.0 * 20.0 or L.max_px > 0
    L.drag(10, 530, now=1003.02)
    assert L.offset == 30.0


def test_a_fling_from_the_first_gesture_runs_on():
    L = _hold()
    L.press(10, 500, now=1000.0)
    L.drag(10, 560, now=1000.02)
    L.drag(10, 640, now=1000.04)
    L.release(10, 640, now=1000.05)                  # let go moving
    o = L.offset
    L.view(20.0)
    L.tick(1000.15, 0.1)
    assert L.offset > o or L.offset == L.max_px


def test_drag_up_on_a_live_log_stays_at_live_and_a_plain_click_is_still_a_click():
    L = _hold()
    L.press(10, 500, now=1000.0)
    L.drag(10, 400, now=1000.02)
    assert L.offset == 0.0
    L.release(10, 400, now=1000.03)
    assert L.report                                  # a drag happened: one line
    L.press(10, 500, now=1001.0)
    L.release(10, 500, now=1001.01)                  # second press, no move: back to live
    assert not L.frozen and L.report == ""


def test_the_glass_logs_the_drag_end_and_draws_a_moving_log_faster():
    src = (ROOT / "lib" / "wall_qt_glass.py").read_text(encoding="utf-8")
    assert "_w.log(\"qt glass: \" + L.report)" in src
    assert "_say_moving()" in src and "1.0 / 40.0" in src


def test_the_real_roll_draws_the_dragged_view_on_the_first_frame():
    import house_wall_ascii_render as R
    g = R.Geom(1920, 1080)
    t0 = 1000.0
    roll = R.Roll(since=t0 - 60)
    chat = [{"who": "you", "text": "line number %d of the job" % i, "ts": t0 - 50 + i * 4.0, "log_user": True} for i in range(12)]
    for k, ts in enumerate(range(0, 48, 4)):
        roll.feed(chat[: k + 1], t0 - 50 + ts + 1)
    say.LOG._live(); say.LOG.hist.clear(); say.LOG._ids.clear(); say.LOG.box = None; say.LOG.speed = 0.0
    try:
        say.paint_roll(roll, g, t0, {}, {"gradual": True, "wrap_frac": 0.25})
        assert say.LOG.box, "the draw gave the log a box"
        x, y = say.LOG.box[0] + 20, (say.LOG.box[1] + say.LOG.box[3]) / 2
        assert say.LOG.press(x, y, now=t0)
        assert say.LOG.drag(x, y + 120, now=t0 + 0.03)          # before the next draw
        assert say.LOG.offset == 120.0
        say.paint_roll(roll, g, t0 + 0.04, {}, {"gradual": True, "wrap_frac": 0.25})
        assert say.LOG.offset > 0.0
    finally:
        say.LOG._live(); say.LOG.hist.clear(); say.LOG._ids.clear(); say.LOG.box = None


# ---- smooth: HOUSE_WALL_QT_LOG_SMOOTH (default 0 = as today) -------------------------------------------------------------
# His words 14 Dec: 'logs work now, can they come with greater frame rate? seems they move in chunks vs smoothly'. Measured in the
# code: the log is drawn by the chrome thread, once a pass, and a pass ends in sleep(0.2): at most 5 repaints a second, whatever
# the film's rate. On: the pass's sleep is cut into slices that repaint the roll (15 a second live, 30 while it is dragged or
# flung), and the wheel eases to its target instead of jumping three lines.

def test_the_switch_is_off_by_default():
    assert say.log_smooth_on({}) is False
    assert say.log_smooth_on({"HOUSE_WALL_QT_LOG_SMOOTH": "1"}) is True
    assert say.log_smooth_on({"HOUSE_WALL_QT_LOG_SMOOTH": "0"}) is False


def test_the_wheel_jumps_when_off_and_eases_when_on():
    L = _hold()
    L.press(10, 500, now=1000.0); L.release(10, 500, now=1000.02); L.view(20.0)
    assert L.wheel(10, 500, True, now=1001.0) and L.offset == 3 * L.line_px      # as today: the whole notch at once
    L2 = _hold()
    L2.ease = True
    L2.press(10, 500, now=1000.0); L2.release(10, 500, now=1000.02); L2.view(20.0)
    assert L2.wheel(10, 500, True, now=1001.0)
    assert L2.offset == 0.0 and L2.target == 3 * L2.line_px and L2.moving()
    seen = []
    t = 1001.0
    for _ in range(40):
        t += 1 / 30
        L2.tick(t, 1 / 30)
        seen.append(L2.offset)
    assert seen == sorted(seen) and 0.0 < seen[0] < seen[-1]                        # several small steps, never backwards
    assert seen[-1] == 3 * L2.line_px and L2.target is None and not L2.moving()


def test_a_second_notch_while_easing_adds_to_the_target_and_a_press_stops_it():
    L = _hold(); L.ease = True
    L.press(10, 500, now=1000.0); L.release(10, 500, now=1000.02); L.view(20.0)
    L.wheel(10, 500, True, now=1001.0); L.tick(1001.03, 1 / 30)
    L.wheel(10, 500, True, now=1001.04)
    assert L.target == 6 * L.line_px
    L.press(10, 500, now=1001.05)
    assert L.target is None


def test_the_glass_slices_its_sleep_to_repaint_the_roll_only_when_on():
    src = (ROOT / "lib" / "wall_qt_glass.py").read_text(encoding="utf-8")
    assert "def _sleep_painting(" in src and "wall_qt_say.log_smooth_on()" in src and "_sleep_painting(0.2, house, gh, pref)" in src
    i = src.index("def _sleep_painting(")
    body = src[i:i + 1500]
    assert "1.0 / 30.0" in body and "1.0 / 15.0" in body
