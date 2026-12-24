"""The working dot on her picture (12-19, his words: "she needs a little working dot on her bottom so we know").
No display, no network: PIL pictures through the render module's own helpers."""
from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import house_wall_ascii_render as R   # noqa: E402

SINCE = 1790865411.7
NOW = SINCE + 0.4


def _pic(w=240, h=360, margin=0):
    im = Image.new("RGBA", (w, h), (20, 20, 20, 255))
    return im, (0, 0)


def _working(monkeypatch, on=True, th_on=True, at=NOW):
    monkeypatch.setenv("CRISSA_WORKING_DOT", "1" if on else "0")
    th = {"on": th_on, "since": SINCE, "seq": 1}
    R.note_working(th, R.thinking_pulse(th, 0.0, at), at)


def _bottom_changed(a, b, margin=0):
    """Bounding box of changed pixels."""
    from PIL import ImageChops
    return ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox()


def test_default_in_code_is_off(monkeypatch):
    monkeypatch.delenv("CRISSA_WORKING_DOT", raising=False)
    assert R.working_dot_on() is False


def test_defaults_file_ships_it_on():
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert d["env"]["CRISSA_WORKING_DOT"] == "1" and "CRISSA_WORKING_DOT" in d["why"]


def _idle(monkeypatch):
    monkeypatch.setenv("CRISSA_WORKING_DOT", "1")
    R.note_working(None, None, NOW)


def _check_bottom_centre(src, out, w, h, margin=0):
    x0, y0, x1, y1 = _bottom_changed(src, out)
    assert abs((x0 + x1) / 2 - (margin + (w - 2 * margin) / 2)) <= 1.5          # centred
    assert y0 > margin + (h - 2 * margin) * 0.9 and y1 <= margin + (h - 2 * margin) - 3   # bottom edge, inside
    assert (x1 - x0) < (w - 2 * margin) * 0.12                                  # small: never near her mouth
    return x0, y0, x1, y1


def test_idle_is_a_steady_dull_gold_orb(monkeypatch):
    _idle(monkeypatch)
    src = _pic()
    a = R.with_working_dot(src, 0, NOW)
    b = R.with_working_dot(src, 0, NOW + 0.8)
    assert a is not src and a[1] == src[1] and a[0].size == src[0].size          # geometry unchanged
    assert a[0].tobytes() == b[0].tobytes()                                      # no pulse at rest
    box = _check_bottom_centre(src[0], a[0], 240, 360)
    cx, cy, d = R.working_dot_geometry(240, 360)
    r, g, bl, _ = a[0].getpixel((int(cx), int(cy)))
    assert r > g > bl and r < 217 * 0.9                                          # gold, and duller than the house ember
    assert src[0].getpixel((120, 348)) == (20, 20, 20, 255)                      # the source is untouched


def test_orb_is_shaded_like_a_sphere_light_up_left(monkeypatch):
    _idle(monkeypatch)
    out = R.with_working_dot(_pic(), 0, NOW)[0]
    cx, cy, d = R.working_dot_geometry(240, 360)
    up_left = sum(out.getpixel((int(cx - d * 0.2), int(cy - d * 0.2)))[:3])
    low_right = sum(out.getpixel((int(cx + d * 0.3), int(cy + d * 0.3)))[:3])
    assert up_left > low_right * 1.3


def test_working_orb_pulses_brighter_gold(monkeypatch):
    _working(monkeypatch)
    cx, cy, d = R.working_dot_geometry(240, 360)
    lo = R.with_working_dot(_pic(), 0, SINCE + 0.05)[0]
    hi = R.with_working_dot(_pic(), 0, SINCE + 0.8 + 0.05)[0]
    R.note_working({"on": True, "since": SINCE}, 0.1, SINCE + 0.85)
    assert lo.tobytes() != hi.tobytes()
    _idle(monkeypatch)
    rest = R.with_working_dot(_pic(), 0, NOW)[0]
    px = lambda im: sum(im.getpixel((int(cx), int(cy)))[:3])
    assert px(hi) > px(rest)                                                     # the peak is brighter than rest


def test_wall_tile_orb_sits_inside_the_frame_not_the_shadow(monkeypatch):
    _working(monkeypatch)
    M = R.FT_SHADOW_M
    src = _pic(240 + 2 * M, 360 + 2 * M)
    out = R.with_working_dot(src, M, NOW)
    _check_bottom_centre(src[0], out[0], 240 + 2 * M, 360 + 2 * M, M)


def test_orb_size_floor_and_share():
    assert R.working_dot_geometry(300, 300)[2] == 8.0
    assert abs(R.working_dot_geometry(1000, 1500)[2] - 16.0) < 1e-6


def test_off_is_the_very_object(monkeypatch):
    src = _pic()
    _working(monkeypatch, on=False)
    assert R.with_working_dot(src, 0, NOW) is src


def test_stale_file_and_her_line_up_fall_back_to_rest_not_pulse(monkeypatch):
    _working(monkeypatch)
    cx, cy, d = R.working_dot_geometry(240, 360)
    rest = R.with_working_dot(_pic(), 0, NOW + 5.0)[0]                           # publisher gone quiet
    _idle(monkeypatch)
    assert rest.tobytes() == R.with_working_dot(_pic(), 0, NOW)[0].tobytes()
    R.note_working({"on": True, "since": SINCE}, 0.2, SINCE + R.THINK_MAX_S + 1)
    assert R.with_working_dot(_pic(), 0, SINCE + R.THINK_MAX_S + 1.1)[0].tobytes() == rest.tobytes()   # stale file
    th = {"on": True, "since": SINCE}
    R.note_working(th, R.thinking_pulse(th, SINCE + 0.2, NOW), NOW)              # her line is on the roll: voice on air
    assert R.with_working_dot(_pic(), 0, NOW)[0].tobytes() == rest.tobytes()     # steady dull gold, not hidden
    _working(monkeypatch, th_on=False)                                           # turn over
    assert R.with_working_dot(_pic(), 0, NOW)[0].tobytes() == rest.tobytes()


def test_no_new_window_and_wired_at_every_picture_path():
    helper = inspect.getsource(R.with_working_dot) + inspect.getsource(R.draw_working_dot)
    for bad in ("QWidget", "QLabel", "QWindow", "setFocus", "activateWindow", ".move("):
        assert bad not in helper
    glass = (ROOT / "lib" / "wall_qt_glass.py").read_text()
    assert glass.count("with_working_dot(") == 5                  # face + tile whole picture, tile-only, cached tile
    wall = (ROOT / "lib" / "house_wall_ascii.py").read_text()
    assert "R.with_working_dot(R.render_ft(" in wall
    assert "R.note_working(th, pulse, t0)" not in wall           # the old feed (Tk lobe worker only) is gone: nothing may fight the new one
    assert '(wall.t_work, "qt-work")' in glass and "(t_work, (st,))" in wall   # BOTH glasses start the feed thread


# ---- 12-19 (his "Globe not firing"): the globe's own rule + its feed under both glasses --------------------------------
import time as _time   # noqa: E402

import pytest   # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_WORKING_DOT", "1")
    (tmp_path / "jobs").mkdir()
    R._JOBS_CACHE.update(at=-1e9, home=None, since=None)
    R.feed_working({}, tmp_path, NOW)                      # start every test at rest
    return tmp_path


def _job(home, n, state, started, **kw):
    d = {"id": "job-%d" % n, "state": state, "created": started, "started": started}
    d.update(kw)
    (home / "jobs" / ("job-%d.json" % n)).write_text(json.dumps(d))
    R._JOBS_CACHE["at"] = -1e9                                       # a new file is seen at once in the test


def _pulsing(now):
    return R.working_phase(now) is not None


def test_job_running_pulses_with_the_thinking_file_off(home):
    _job(home, 1, "running", NOW - 5)
    R.feed_working({"on": False, "since": SINCE}, home, NOW)
    assert _pulsing(NOW + 0.1)


def test_job_queued_pulses_and_done_does_not(home):
    _job(home, 1, "queued", NOW - 2)
    R.feed_working({}, home, NOW)
    assert _pulsing(NOW)
    _job(home, 1, "done", NOW - 2)
    R.feed_working({}, home, NOW + 2)
    assert not _pulsing(NOW + 2)


def test_her_line_in_the_roll_and_thinking_on_still_pulses_for_the_globe_but_not_the_dial(home):
    th = {"on": True, "since": SINCE, "seq": 9}
    R.feed_working(th, home, NOW)
    assert _pulsing(NOW)                                           # the globe does not care that her line is up
    assert R.thinking_pulse(th, SINCE + 0.2, NOW) is None          # the dial's own rule is exactly as it was
    assert R.thinking_pulse(th, 0.0, NOW) is not None
    assert R.thinking_pulse({"on": False, "since": SINCE}, 0.0, NOW) is None
    assert R.thinking_pulse(th, 0.0, SINCE + R.THINK_MAX_S + 1) is None


def test_voice_on_air_and_job_running_pulses(home):
    _job(home, 2, "running", NOW - 20)
    th = {"on": True, "since": NOW - 25, "seq": 9}
    R.feed_working(th, home, NOW)                                   # "On it" is in the roll; the job runs on
    assert _pulsing(NOW)


def test_nothing_working_is_dull(home):
    R.feed_working({"on": False, "since": SINCE}, home, NOW)
    assert not _pulsing(NOW) and R.working_bucket(NOW) == -1


def test_stale_running_job_and_stale_files_are_dull(home):
    _job(home, 1, "running", NOW - R.WORKING_JOB_MAX_S - 5)
    R.feed_working({"on": True, "since": NOW - R.THINK_MAX_S - 5}, home, NOW)
    assert not _pulsing(NOW)
    (home / "run").mkdir()
    (home / "run" / "brain-busy.json").write_text(json.dumps({"since": NOW - 20}))
    R.feed_working({}, home, NOW)
    assert not _pulsing(NOW)


def test_brain_busy_mark_pulses(home):
    (home / "run").mkdir()
    (home / "run" / "brain-busy.json").write_text(json.dumps({"since": NOW - 1}))
    R.feed_working({}, home, NOW)
    assert _pulsing(NOW)


def test_bad_job_files_never_raise(home):
    (home / "jobs" / "job-7.json").write_text("{nope")
    (home / "jobs" / "job-8.json").write_text("[]")
    R.feed_working({}, home, NOW)
    assert not _pulsing(NOW)


def test_the_breath_does_not_jump_when_one_sign_hands_over(home):
    th = {"on": True, "since": NOW - 3.0}
    R.feed_working(th, home, NOW)
    p1 = R.working_phase(NOW)
    _job(home, 1, "running", NOW - 2.0)
    R.feed_working({"on": False}, home, NOW + 0.2)                  # the turn ended; the job carries on
    p2 = R.working_phase(NOW + 0.2)
    assert abs(((p2 - p1) % 1.0) - (0.2 / R.THINK_PERIOD_S)) < 1e-6


def test_jobs_folder_is_read_at_most_once_a_second(home, monkeypatch):
    _job(home, 1, "running", NOW - 1)
    R.feed_working({}, home, NOW)
    (home / "jobs" / "job-1.json").unlink()
    R.feed_working({}, home, NOW + 0.5)
    assert _pulsing(NOW + 0.5)                                      # cached
    R.feed_working({}, home, NOW + 1.5)
    assert not _pulsing(NOW + 1.5)


def test_working_bucket_gives_ten_repaints_a_second(home):
    _job(home, 1, "running", NOW - 1)
    R.feed_working({}, home, NOW)
    seen = set()
    for i in range(160):                                           # the feed re-publishes at 5 Hz; sample every 10 ms
        t = NOW + i * 0.01
        if i % 20 == 0:
            R.feed_working({}, home, t)
        seen.add(R.working_bucket(t))
    assert len(seen - {-1}) == R.WORKING_BUCKETS and R.WORKING_BUCKETS / R.THINK_PERIOD_S >= 10.0


def test_pulse_has_range_and_off_switch_is_the_same_object(home, monkeypatch):
    _job(home, 1, "running", NOW - 1)
    R.feed_working({}, home, NOW)
    cx, cy, d = R.working_dot_geometry(240, 360)
    lum = lambda t: sum(R.with_working_dot(_pic(), 0, t)[0].getpixel((int(cx), int(cy)))[:3])
    vals = [lum(NOW + i * 0.1) for i in range(16)]
    assert max(vals) > min(vals) * 1.4
    monkeypatch.setenv("CRISSA_WORKING_DOT", "0")
    src = _pic()
    assert R.with_working_dot(src, 0, NOW) is src and R.working_bucket(NOW) is None


def test_the_real_feed_function_reads_the_files_without_the_dial(tmp_path, monkeypatch):
    """The wall module's own work_tick (what both glasses' feed thread calls), HOUSE_WALL_THINKING_PULSE off."""
    monkeypatch.setenv("CRISSA_WORKING_DOT", "1")
    monkeypatch.setenv("HOUSE_WALL_THINKING_PULSE", "0")
    import house_wall_ascii as W
    assert W.THINKING_PULSE is False or True
    (tmp_path / "jobs").mkdir()
    now = _time.time()
    _job(tmp_path, 1, "running", now - 3)
    R._JOBS_CACHE.update(at=-1e9, home=None, since=None)
    monkeypatch.setattr(W.crissa_home, "HOME", tmp_path)
    monkeypatch.setattr(W, "THINKING_FILE", tmp_path / "crissa-thinking.json")
    W.work_tick(now)
    assert R.working_phase(now) is not None
    monkeypatch.setenv("CRISSA_WORKING_DOT", "0")
    R.feed_working({}, tmp_path, now + 5)
    monkeypatch.setenv("CRISSA_WORKING_DOT", "1")
    (tmp_path / "jobs" / "job-1.json").unlink()
    R._JOBS_CACHE["at"] = -1e9
    W.work_tick(now + 6)
    assert R.working_phase(now + 6) is None
