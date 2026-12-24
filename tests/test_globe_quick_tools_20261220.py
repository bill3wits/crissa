"""Globe, 12-20 (his live take 05:25: read_document x4 / calculate x6 inside one turn never showed gold; the turn's look
flickered between on air and waiting while she spoke). Quick tool rounds show gold to a floor; the log keeps the real
time; a spoken frame holds the air for FRAME_HOLD_S. No display, no network."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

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
    monkeypatch.delenv("CRISSA_WORKING_DOT_TOOL_MIN_S", raising=False)
    monkeypatch.delenv("EAR_BRIDGE_TOOL_ROUND_MARK", raising=False)
    (tmp_path / "jobs").mkdir()
    (tmp_path / "run").mkdir()
    _reset()
    return tmp_path


def _mark(home, since, ended=None, token=1, name="calculate"):
    d = {"since": since, "token": token, "name": name}
    if ended is not None:
        d["ended"] = ended
    (home / "run" / "tool-round.json").write_text(json.dumps(d))
    R._TOOL_CACHE["at"] = -1e9


def _rows(rows):
    return [json.loads(x.split(" ", 1)[1]) for x in rows]


def _tick(th, home, t, rows, voice=False):
    R.feed_working(th, home, t, voice=voice, log=rows.append)


TH = {"on": True, "since": NOW - 1}


def test_an_80ms_round_shows_gold_for_the_floor_then_the_turns_look(home):
    rows = []
    _tick(TH, home, NOW, rows)
    assert R.working_state(NOW) == "turn_waiting"
    _mark(home, NOW + 1.0, NOW + 1.08)                              # the round began and ended between two ticks
    _tick(TH, home, NOW + 1.2, rows)
    assert R.working_state(NOW + 1.2) == "tools"
    _tick(TH, home, NOW + 2.0, rows)
    assert R.working_state(NOW + 2.0) == "tools"                    # still inside since + 1.2
    _tick(TH, home, NOW + 2.3, rows)
    assert R.working_state(NOW + 2.3) == "turn_waiting"
    last = _rows(rows)[-1]
    assert last["from"] == "tools" and last["tools_n"] == 1
    assert last["tool_s"] == pytest.approx(0.08, abs=0.001)         # the machine's time
    assert last["shown_s"] == pytest.approx(1.1, abs=0.01)          # what the eye had (entered at 1.2, left at 2.3)
    assert _rows(rows)[-2]["to"] == "tools" and _rows(rows)[-2]["tool"] == "calculate"


def test_three_quick_rounds_extend_one_spell(home):
    rows = []
    _tick(TH, home, NOW, rows)
    t = NOW + 1.0
    for i in range(3):                                              # rounds 0.08 s long, 0.5 s apart
        _mark(home, t, t + 0.08, token=i + 1)
        for k in range(3):
            _tick(TH, home, t + 0.1 + k * 0.2, rows)
            assert R.working_state(t + 0.1 + k * 0.2) == "tools"
        t += 0.5
    _tick(TH, home, t + 2.0, rows)
    rs = _rows(rows)
    assert [r["to"] for r in rs] == ["turn_waiting", "tools", "turn_waiting"]
    assert rs[-1]["tools_n"] == 3 and rs[-1]["tool_s"] == pytest.approx(0.24, abs=0.001)


def test_a_running_mark_holds_gold(home):
    rows = []
    _mark(home, NOW)                                                # no "ended"
    for dt in (0.5, 5.0, 30.0, 80.0):
        _tick(TH, home, NOW + dt, rows)
        assert R.working_state(NOW + dt) == "tools"
    _tick(TH, home, NOW + 95.0, rows)                               # past the 90 s cap: a crashed bridge's leftover
    assert R.working_state(NOW + 95.0) != "tools" and "tool_mark_stale" in R._STATE["sg"]["odd"]


def test_floor_zero_is_the_exact_machine_time(home, monkeypatch):
    monkeypatch.setenv("CRISSA_WORKING_DOT_TOOL_MIN_S", "0")
    _tick(TH, home, NOW, [])
    _mark(home, NOW + 1.0, NOW + 1.5)
    _tick(TH, home, NOW + 1.4, [])
    assert R.working_state(NOW + 1.4) == "tools"
    _tick(TH, home, NOW + 1.6, [])
    assert R.working_state(NOW + 1.6) == "turn_waiting"


def test_a_long_round_is_gold_to_its_real_end(home):
    _tick(TH, home, NOW, [])
    _mark(home, NOW + 1.0, NOW + 4.0)
    _tick(TH, home, NOW + 3.9, [])
    assert R.working_state(NOW + 3.9) == "tools"
    _tick(TH, home, NOW + 4.1, [])
    assert R.working_state(NOW + 4.1) == "turn_waiting"


def test_the_mark_is_read_at_five_hz(home):
    assert R.WORKING_TOOL_EVERY_S <= 0.2
    assert R.tool_min_s({}) == pytest.approx(1.2)
    assert R.tool_min_s({"CRISSA_WORKING_DOT_TOOL_MIN_S": "x"}) == pytest.approx(1.2)


def test_bridge_mark_off_writes_nothing(home, monkeypatch):
    from crissa_bridge import think_gate as G
    monkeypatch.setenv("EAR_BRIDGE_TOOL_ROUND_MARK", "0")
    G.tool_begin(1, "calculate", home=home, now=NOW)
    G.tool_end(home=home)
    assert not (home / "run" / "tool-round.json").exists()


def test_a_turns_end_leaves_no_running_mark(home):
    from crissa_bridge import think_gate as G
    G.tool_begin(7, "read_document", home=home, now=NOW)            # a round whose end was never called (cancelled turn)
    assert "ended" not in json.loads(G.tool_path(home).read_text())
    G.tool_end(home=home, now=NOW + 0.3)                            # what _finish_dispatch does
    d = json.loads(G.tool_path(home).read_text())
    assert d["ended"] == NOW + 0.3 and d["since"] == NOW
    G.tool_begin(8, "calculate", home=home, now=NOW + 5)            # a fresh begin writes a mark without "ended"
    assert "ended" not in json.loads(G.tool_path(home).read_text())


def test_alternating_head_and_headless_frames_never_flip_to_waiting(home):
    rows = []
    _tick(TH, home, NOW, rows)
    t = NOW + 1.0
    R.note_frame(True, t)
    for i in range(30):                                             # 0.1-0.3 s apart, head / no head / no head ...
        t += 0.1 + 0.1 * (i % 3)
        R.note_frame(i % 2 == 0, t)
        _tick(TH, home, t, rows)                                    # the sound poll's tick keeps the spell fresh
        assert R.working_state(t) == "turn_on_air", i
    assert not [r for r in _rows(rows) if r["to"] == "turn_waiting" and r["from"] == "turn_on_air"]


def test_a_real_gap_flips_to_waiting_within_the_hold(home):
    _tick(TH, home, NOW, [])
    R.note_frame(True, NOW + 1.0)
    for dt, want in ((R.FRAME_HOLD_S - 0.01, "turn_on_air"), (R.FRAME_HOLD_S + 0.05, "turn_waiting")):
        _tick(TH, home, NOW + 1.0 + dt, [])
        assert R.working_state(NOW + 1.0 + dt) == want
    R.note_frame(False, NOW + 3.0)                                  # a 2 s pause clip
    _tick(TH, home, NOW + 3.0, [])
    assert R.working_state(NOW + 3.0) == "turn_waiting"


def test_frame_mode_falls_back_to_the_sink_after_30_s(home):
    _tick(TH, home, NOW, [], voice=True)
    R.note_frame(True, NOW + 1.0)
    R.feed_working(TH, home, NOW + 20.0, voice=True)
    assert R.working_state(NOW + 20.0) == "turn_waiting"            # drawn mode: the picture decides, the sink does not
    R.feed_working(TH, home, NOW + 40.0, voice=True)
    assert R.working_state(NOW + 40.0) == "turn_on_air"             # no head for FRAME_MODE_S: the sink's word


def test_the_row_fields(home):
    rows = []
    _tick(TH, home, NOW, rows)
    _mark(home, NOW + 1.0, NOW + 1.1)
    _tick(TH, home, NOW + 1.1, rows)
    _tick(TH, home, NOW + 3.0, rows)
    into, out = _rows(rows)[-2], _rows(rows)[-1]
    assert into["tool"] == "calculate" and into["tool_call"] is True
    assert {"tool_s", "shown_s", "tools_n", "over_voice_s"} <= set(out)


def test_job_spell_keeps_the_state_time(home):
    rows = []
    (home / "jobs" / "job-1.json").write_text(json.dumps({"id": "job-1", "state": "running", "created": NOW, "started": NOW}))
    R._JOBS_CACHE["at"] = -1e9
    _tick({}, home, NOW + 1.0, rows)
    assert _rows(rows)[-1]["to"] == "tools"
    (home / "jobs" / "job-1.json").unlink()
    R._JOBS_CACHE["at"] = -1e9
    _tick({}, home, NOW + 301.0, rows)
    out = _rows(rows)[-1]
    assert out["from"] == "tools" and out["tool_s"] == out["shown_s"] and out["tools_n"] == 0


def test_switch_listed_with_a_plain_line():
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert d["env"]["CRISSA_WORKING_DOT_TOOL_MIN_S"] == "1.2" and d["why"]["CRISSA_WORKING_DOT_TOOL_MIN_S"]
