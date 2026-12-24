"""The globe's states (12-19, his words: "make it clear it is tools ... when she takes turns would help explain silence ...
pulse mint, gold when tools, dim gold when paused"; then: tie the turn to the frame, follow the machine's clock for tools).
rest = dull gold steady; tools = gold breathing; turn_waiting = mint breathing; turn_on_air = mint steady.
No display, no network: the render module's own helpers and the wall module's own feed thread."""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import house_wall_ascii_render as R   # noqa: E402

NOW = 1790865411.7


def _reset():
    R._STATE.clear()
    R._FRAME.update(spoken=False, at=-1e9, head_at=-1e9)
    R._WORKING.update(since=None, at=0.0, kind=None)
    R._JOBS_CACHE.update(at=-1e9, home=None, since=None, id=None)
    R._TOOL_CACHE.update(at=-1e9, home=None, val=None)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_WORKING_DOT", "1")
    monkeypatch.delenv("CRISSA_WORKING_DOT_TURN", raising=False)
    (tmp_path / "jobs").mkdir()
    (tmp_path / "run").mkdir()
    _reset()
    return tmp_path


def _job(home, state, started, n=1):
    (home / "jobs" / ("job-%d.json" % n)).write_text(json.dumps({"id": "job-%d" % n, "state": state, "created": started, "started": started}))
    R._JOBS_CACHE["at"] = -1e9


def _tool(home, since, name="read_document"):
    (home / "run" / "tool-round.json").write_text(json.dumps({"since": since, "token": 3, "name": name}))
    R._TOOL_CACHE["at"] = -1e9


def _no_tool(home):
    p = home / "run" / "tool-round.json"
    p.exists() and p.unlink()
    R._TOOL_CACHE["at"] = -1e9


def _think(on=True, since=NOW - 1):
    return {"on": on, "since": since}


def test_each_state_from_its_real_signals(home):
    R.feed_working({}, home, NOW)
    assert R.working_state(NOW) == "rest"
    R.feed_working(_think(), home, NOW + 0.2)                       # brain composing, nothing on the air
    assert R.working_state(NOW + 0.2) == "turn_waiting"
    R.feed_working(_think(), home, NOW + 0.4, voice=True)           # the sink holds her voice (no drawn head seen)
    assert R.working_state(NOW + 0.4) == "turn_on_air"
    _tool(home, NOW + 0.3)
    R.feed_working(_think(), home, NOW + 0.6, voice=True)
    assert R.working_state(NOW + 0.6) == "tools"
    _no_tool(home)
    _job(home, "running", NOW - 3)
    R.feed_working({}, home, NOW + 2.0)
    assert R.working_state(NOW + 2.0) == "tools"


def test_brain_busy_mark_is_a_turn_not_tools(home):
    (home / "run" / "brain-busy.json").write_text(json.dumps({"since": NOW - 1}))
    R.feed_working({}, home, NOW)
    assert R.working_state(NOW) == "turn_waiting"


def test_precedence_tools_over_turn_over_rest(home):
    _tool(home, NOW - 1)
    R.feed_working(_think(), home, NOW, voice=True)
    assert R.working_state(NOW) == "tools"
    _no_tool(home)
    R.feed_working(_think(), home, NOW + 1.5, voice=True)
    assert R.working_state(NOW + 1.5) == "turn_on_air"
    R.feed_working({"on": False}, home, NOW + 2.0, voice=False)
    assert R.working_state(NOW + 2.0) == "rest"


def test_switch_off_is_todays_gold_for_any_work(home, monkeypatch):
    monkeypatch.setenv("CRISSA_WORKING_DOT_TURN", "0")
    _tool(home, NOW - 1)                                            # the tool mark is not even read
    R.feed_working(_think(), home, NOW, voice=True)
    assert R.working_state(NOW) == "tools"                          # thinking on = gold, as before
    _no_tool(home)
    R.feed_working({}, home, NOW + 1.5, voice=True)
    assert R.working_state(NOW + 1.5) == "rest"                     # a voice alone is no work, as before
    assert 2000 != R.working_bucket(NOW)


def test_dot_switch_off_means_no_orb_and_no_rows(home, monkeypatch):
    rows = []
    monkeypatch.setenv("CRISSA_WORKING_DOT", "0")
    R.feed_working(_think(), home, NOW, log=rows.append)
    assert R.working_bucket(NOW) is None and rows == []


def test_staleness_caps(home):
    _tool(home, NOW - R.TOOL_MARK_MAX_S - 5)
    R.feed_working({}, home, NOW)
    assert R.working_state(NOW) == "rest"
    assert "tool_mark_stale" in R._STATE["sg"]["odd"]
    R.feed_working({"on": True, "since": NOW - R.THINK_MAX_S - 5}, home, NOW + 1.5)
    assert R.working_state(NOW + 1.5) == "rest"
    assert "turn_mark_stale" in R._STATE["sg"]["odd"]
    (home / "run" / "tool-round.json").write_text("{nope")
    R._TOOL_CACHE["at"] = -1e9
    R.feed_working({}, home, NOW + 3)                               # a broken file = that sign is off, never raises
    assert R.working_state(NOW + 3) == "rest"


def test_bucket_changes_with_the_state_not_only_the_slice(home):
    _job(home, "running", NOW - 1)
    R.feed_working(_think(since=NOW - 1), home, NOW, voice=False)
    tools_b = R.working_bucket(NOW)
    _job(home, "done", NOW - 1)
    R.feed_working(_think(since=NOW - 1), home, NOW + 0.0001, voice=False)
    wait_b = R.working_bucket(NOW + 0.0001)
    assert tools_b < 1000 <= wait_b < 2000                          # the same breath slice, a different bucket
    R.feed_working(_think(since=NOW - 1), home, NOW + 0.0002, voice=True)
    assert R.working_bucket(NOW + 0.0002) == 2000
    R.feed_working({"on": False}, home, NOW + 5, voice=False)
    assert R.working_bucket(NOW + 5) == -1


def test_the_breath_does_not_jump_inside_a_turn_or_across_a_hand_over(home):
    R.feed_working(_think(since=NOW - 3.0), home, NOW)
    p1 = R.working_phase(NOW)
    _tool(home, NOW - 1.0)                                          # a tool starts mid turn: colour changes, breath goes on
    R.feed_working(_think(since=NOW - 3.0), home, NOW + 0.2)
    p2 = R.working_phase(NOW + 0.2)
    assert abs(((p2 - p1) % 1.0) - 0.2 / R.THINK_PERIOD_S) < 1e-6


def test_on_air_by_the_frame_and_the_pause_inside_a_reply(home):
    th = _think()
    R.feed_working(th, home, NOW)
    assert R.working_state(NOW) == "turn_waiting"
    R.note_frame(True, NOW + 0.5)                                   # the drawn head is on this very frame
    assert R.working_state(NOW + 0.5) == "turn_on_air"
    R.note_frame(False, NOW + 0.54)                                 # a pause clip inside the reply: no drawn head
    R.feed_working(th, home, NOW + 0.6, voice=True)                 # 12-20: a head-less picture inside the hold keeps the air
    assert R.working_state(NOW + 0.6) == "turn_on_air"
    R.note_frame(False, NOW + 1.2)                                  # a real pause (a pause clip: past the hold): waiting
    R.feed_working(th, home, NOW + 1.2, voice=True)                 # even with the sink still held: the picture decides
    assert R.working_state(NOW + 1.2) == "turn_waiting"
    R.note_frame(True, NOW + 1.5)
    assert R.working_state(NOW + 1.5) == "turn_on_air"
    R.feed_working({"on": False}, home, NOW + 2.0, voice=False)
    R.note_frame(False, NOW + 2.0)
    assert R.working_state(NOW + 2.0) == "rest"


def test_log_row_one_per_change_none_while_steady(home):
    rows = []
    th = _think()
    for i in range(10):                                             # ten ticks of the same state
        R.feed_working(th, home, NOW + i * 0.2, log=rows.append)
    assert len(rows) == 1
    r = json.loads(rows[0].split(" ", 1)[1])
    assert r["event"] == "globe_state" and r["from"] == "rest" and r["to"] == "turn_waiting" and r["brain"] is True
    assert set(r["age_s"]) >= {"voice", "brain", "tool", "job"} and r["odd"] == []
    R.feed_working(th, home, NOW + 2.5, log=rows.append)           # the feed keeps going (5 Hz) while frames arrive
    for i in range(5):
        R.note_frame(True, NOW + 2.5 + i * 0.04)
    rows2 = [json.loads(x.split(" ", 1)[1]) for x in rows[1:]]
    assert len(rows2) == 1 and rows2[0]["to"] == "turn_on_air"
    assert rows2[0]["waited_s"] == pytest.approx(2.5, abs=0.01)    # entered waiting at NOW, on air at NOW+2.5


def test_odd_voice_without_a_turn_keeps_the_three_looks(home):
    rows = []
    R.feed_working({}, home, NOW, voice=True, log=rows.append)
    r = json.loads(rows[0].split(" ", 1)[1])
    assert r["to"] == "turn_on_air" and "voice_without_turn" in r["odd"]
    _tool(home, NOW + 1)
    R.feed_working({}, home, NOW + 1.5, voice=True, log=rows.append)
    assert "tool_without_turn" in json.loads(rows[-1].split(" ", 1)[1])["odd"]


def test_tool_starting_over_the_voice_is_gold_at_once_and_ending_returns_to_mint_steady(home):
    rows = []
    th = _think()
    R.feed_working(th, home, NOW, voice=True, log=rows.append)       # her voice is on the air, mint steady
    assert R.working_state(NOW) == "turn_on_air"
    _tool(home, NOW + 1.0)
    R.feed_working(th, home, NOW + 1.0, voice=True, log=rows.append)  # the machine's clock: gold at the tool's start
    assert R.working_state(NOW + 1.0) == "tools"
    into = json.loads(rows[-1].split(" ", 1)[1])
    assert into["to"] == "tools" and into["voice_on_air"] is True
    for i in range(1, 5):
        R.feed_working(th, home, NOW + 1.0 + i * 0.4, voice=True, log=rows.append)
    _no_tool(home)
    R.feed_working(th, home, NOW + 3.0, voice=True, log=rows.append)  # the tool returns while the voice plays
    assert R.working_state(NOW + 3.0) == "turn_on_air"
    out = json.loads(rows[-1].split(" ", 1)[1])
    assert out["from"] == "tools" and out["to"] == "turn_on_air" and out["voice_on_air"] is True
    assert out["tool_s"] == pytest.approx(2.0, abs=0.01) and out["over_voice_s"] == pytest.approx(2.0, abs=0.45)


def test_a_job_ends_on_its_own_clock_not_the_broadcast(home):
    rows = []
    _job(home, "running", NOW - 5)
    R.feed_working(_think(), home, NOW, voice=False, log=rows.append)
    assert R.working_state(NOW) == "tools"
    _job(home, "done", NOW - 5)
    R.feed_working(_think(), home, NOW + 1.5, voice=False, log=rows.append)   # done = gold ends here, voice or none
    assert R.working_state(NOW + 1.5) == "turn_waiting"


def _px(state_now, phase_now, kind):
    cx, cy, d = R.working_dot_geometry(490, 740)
    im = Image.new("RGBA", (490, 740), (110, 110, 110, 255))
    R.draw_working_dot(im, 0, phase_now, kind)
    return im.getpixel((int(cx), int(cy)))[:3]


def _hue_is(rgb, which):
    r, g, b = rgb
    return (r > b + 30 and r >= g) if which == "gold" else (g > r + 30 and g >= b - 10)


def test_the_qt_glass_path_paints_mint_gold_and_dull_gold(home, monkeypatch):
    """The wall module's own feed thread (t_work, the thread BOTH glasses start) -> the bucket -> the same
    with_working_dot the glass paints with: the orb's own pixels."""
    import house_wall_ascii as W
    monkeypatch.setattr(W.crissa_home, "HOME", home)
    monkeypatch.setattr(W, "THINKING_FILE", home / "crissa-thinking.json")
    st = W.State()
    st.sound_crissa = {"mouth_sink": False}
    t = threading.Thread(target=W.t_work, args=(st,), daemon=True)
    t.start()
    try:
        def center(now):
            cx, cy, d = R.working_dot_geometry(490, 740)
            src = (Image.new("RGBA", (490, 740), (110, 110, 110, 255)), (0, 0))
            out = R.with_working_dot(src, 0, now)
            return out[0].getpixel((int(cx), int(cy)))[:3]

        def wait_state(want):
            end = time.time() + 3.0
            while time.time() < end:
                if R.working_state(time.time()) == want:
                    return True
                time.sleep(0.05)
            return False

        assert wait_state("rest") and R.working_bucket(time.time()) == -1
        dull = center(time.time())
        assert _hue_is(dull, "gold") and max(dull) < 200                          # dull gold, steady
        (home / "crissa-thinking.json").write_text(json.dumps({"on": True, "since": time.time(), "seq": 1}))
        assert wait_state("turn_waiting")
        b_wait = R.working_bucket(time.time())
        assert 1000 <= b_wait < 2000
        assert _hue_is(center(time.time()), "mint")
        with st.lock:
            st.sound_crissa = {"mouth_sink": True}                                 # the sink holds her voice
        assert wait_state("turn_on_air") and R.working_bucket(time.time()) == 2000
        assert _hue_is(center(time.time()), "mint")
        _tool(home, time.time())
        assert wait_state("tools")
        g = center(time.time())
        assert _hue_is(g, "gold") and R.working_bucket(time.time()) < 1000
    finally:
        st.stop.set()
        t.join(2)


def test_tool_mark_is_written_and_cleared_by_the_bridge_helpers(tmp_path):
    sys.path.insert(0, str(ROOT / "modules" / "ear"))
    from crissa_bridge import think_gate as G
    G.tool_begin(5, "read_document,calculate", home=tmp_path, now=NOW)
    d = json.loads((tmp_path / "run" / "tool-round.json").read_text())
    assert d["since"] == NOW and d["token"] == 5 and "read_document" in d["name"]
    G.tool_end(home=tmp_path, now=NOW + 0.08)                                    # 12-20: ended, not deleted
    d = json.loads((tmp_path / "run" / "tool-round.json").read_text())
    assert d["ended"] == NOW + 0.08 and d["since"] == NOW and d["token"] == 5
    G.tool_end(home=tmp_path, now=NOW + 9)                                       # a second end changes nothing, never raises
    assert json.loads((tmp_path / "run" / "tool-round.json").read_text())["ended"] == NOW + 0.08


def test_wired_where_the_bridge_runs_the_tool_and_the_glass_takes_a_frame():
    br = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()
    a, b = br.index("think_gate.tool_begin("), br.index("think_gate.tool_end()")
    assert "display_call.run(calls, DISPLAY_TOOL_URL)" in br[a:b]               # begin/end bracket the real run
    assert br.count("think_gate.tool_end()") >= 2                                # and the turn's end clears it
    assert "R.note_frame(" in (ROOT / "lib" / "wall_qt_glass.py").read_text()
    assert "R.note_frame(" in (ROOT / "lib" / "house_wall_ascii.py").read_text()
