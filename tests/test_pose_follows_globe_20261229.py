"""POSE FOLLOWS THE GLOBE (Build 31, 2026-12-29; HOUSE_POSE_FOLLOWS_GLOBE, default 0).

Shared pure-stdlib reader lib/globe_tools.py drives both the Wall globe (lib/house_wall_ascii_render.py)
and the player's heads-down pose (lib/tool_work_down.py). Zero edits to ear_bridge.py.
Model-free: uses test_tool_work_down_20261129's stand-in playhead with the real Graph and Sequencer.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import globe_tools as GT  # noqa: E402
import house_wall_ascii_render as R  # noqa: E402
import tool_work_down as T  # noqa: E402

_spec = importlib.util.spec_from_file_location("twd_harness_globe", ROOT / "tests" / "test_tool_work_down_20261129.py")
_H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_H)

COND = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
ANCHORS = _H.ANCHORS
WORKS = _H.WORKS
NOW = 1798521709.0  # 2026-12-29T05:21:49Z


def _reset_wall():
    R._STATE.clear()
    R._FRAME.update(spoken=False, at=-1e9, head_at=-1e9)
    R._WORKING.update(since=None, at=0.0, kind=None)
    R._JOBS_CACHE.update(at=-1e9, home=None, since=None, id=None)
    R._TOOL_CACHE.update(at=-1e9, home=None, val=None)


def _setup_home(tmp_path):
    (tmp_path / "jobs").mkdir(exist_ok=True)
    (tmp_path / "run").mkdir(exist_ok=True)
    _reset_wall()
    return tmp_path


def _write_job(home, name, state, started, kind=None):
    d = {"id": name, "state": state, "created": started, "started": started}
    if kind:
        d["kind"] = kind
    (home / "jobs" / ("%s.json" % name)).write_text(json.dumps(d), encoding="utf-8")


def _write_tool(home, since, ended=None, token=1, name="calculate"):
    d = {"since": since, "token": token, "name": name}
    if ended is not None:
        d["ended"] = ended
    (home / "run" / "tool-round.json").write_text(json.dumps(d), encoding="utf-8")


def _write_think(home, on, since):
    (home / "crissa-thinking.json").write_text(json.dumps({"on": on, "since": since}), encoding="utf-8")


def _step(tw, ph, clock, dt, *, home, busy=False, warm=None):
    clock.t += dt
    if ph._cam is not None and clock.t >= ph._cam["t0"] + ph._cam["dur"]:
        ph.cam_done()
    tw.tick(ph, busy=busy, anchors=ANCHORS, home=home, warm=warm)


def _settle_down(tw, ph, clock, *, home, warm=None):
    tw.tick(ph, busy=False, anchors=ANCHORS, home=home, warm=warm)
    clock.t += T.settle_s() + 0.01
    tw.tick(ph, busy=False, anchors=ANCHORS, home=home, warm=warm)
    if ph._cam is not None:
        clock.t += ph._cam["dur"] + 0.01
        ph.cam_done()


def test_switch_off_is_completely_inert(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUSE_POSE_FOLLOWS_GLOBE", raising=False)
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    home = _setup_home(tmp_path)
    _write_job(home, "job-1", "queued", NOW - 1)
    _write_tool(home, NOW - 1)
    called = []
    monkeypatch.setattr(GT, "tools_state", lambda *a, **kw: called.append("tools") or {})
    monkeypatch.setattr(GT, "thinking_active", lambda *a, **kw: called.append("think") or False)
    warms = []
    tw, ph, clock, _ = _H._world()
    clock.t = NOW
    _settle_down(tw, ph, clock, home=home, warm=lambda: warms.append(1))
    assert not called and not warms
    assert tw.film is None and not tw.want and ph.key == "v2-listen-screen"


def test_queued_fill_and_judge_check_drive_down(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_POSE_FOLLOWS_GLOBE", "1")
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    home = _setup_home(tmp_path)
    _write_job(home, "job-28", "queued", NOW - 2)
    warms = []
    tw, ph, clock, _ = _H._world()
    clock.t = NOW
    tw.tick(ph, anchors=ANCHORS, home=home, warm=lambda: warms.append(1))
    assert tw.want is True and tw.by == "globe: job-28" and len(warms) == 1
    assert tw.film is None  # waiting for settle_s
    clock.t += T.settle_s() + 0.01
    tw.tick(ph, anchors=ANCHORS, home=home, warm=lambda: warms.append(1))
    assert tw.film in WORKS and ph._cam["to"] == tw.film
    assert len(warms) == 1  # warmed once per spell

    # Switch to a queued judge check while finishing/re-entering
    (home / "jobs" / "job-28.json").unlink()
    _write_job(home, "job-29", "queued", NOW, kind="judge")
    clock.t += 2.0
    tw._globe_cache.clear()
    tw.tick(ph, anchors=ANCHORS, home=home)
    assert tw.film in WORKS

    # Fresh start with judge check directly
    tw2, ph2, clock2, _ = _H._world()
    clock2.t = NOW + 5.0
    _settle_down(tw2, ph2, clock2, home=home)
    assert tw2.film in WORKS and tw2.by == "globe: job-29"


def test_tool_round_and_ended_floor_and_stale_mark(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_POSE_FOLLOWS_GLOBE", "1")
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    monkeypatch.setenv("CRISSA_WORKING_DOT_TOOL_MIN_S", "1.2")
    home = _setup_home(tmp_path)
    tw, ph, clock, _ = _H._world()
    clock.t = NOW

    # Running tool-round drives down
    _write_tool(home, NOW - 0.1, name="read_document")
    _settle_down(tw, ph, clock, home=home)
    assert tw.film in WORKS and tw.by == "globe: read_document"

    # Ended quick round stays down within tool_min_s (1.2 s)
    _write_tool(home, NOW + 2.0, ended=NOW + 2.08, token=2, name="calculate")
    clock.t = NOW + 2.5
    tw._globe_cache.clear()
    tw.tick(ph, anchors=ANCHORS, home=home)
    assert tw.film in WORKS and tw.land is None

    # Past floor: lifts up cleanly
    clock.t = NOW + 3.4
    tw.tick(ph, anchors=ANCHORS, home=home)
    assert tw.land is not None and tw.land["why"] == "globe clear"

    # Stale mark (> 90 s) ignored
    tw2, ph2, clock2, _ = _H._world()
    clock2.t = NOW + 200.0
    _write_tool(home, clock2.t - GT.TOOL_MAX_S_DEFAULT - 5.0, name="stuck_tool")
    _settle_down(tw2, ph2, clock2, home=home)
    assert tw2.film is None and not tw2.want


def test_long_gold_job_stays_down_past_60s_then_clears(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_POSE_FOLLOWS_GLOBE", "1")
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    monkeypatch.setenv("HOUSE_TOOL_WORK_MAX_S", "60")
    home = _setup_home(tmp_path)
    tw, ph, clock, _ = _H._world()
    clock.t = NOW
    _write_job(home, "job-long", "running", NOW)
    _settle_down(tw, ph, clock, home=home)
    assert tw.film in WORKS

    # Step past 60 s all the way to 149 s: stays heads-down
    for _ in range(150):
        _step(tw, ph, clock, 1.0, home=home)
        assert tw.film in WORKS and tw.land is None

    # Job finishes: lifts up with "globe clear"
    (home / "jobs" / "job-long.json").unlink()
    _step(tw, ph, clock, 1.5, home=home)
    assert tw.land is not None and tw.land["why"] == "globe clear"
    clock.t = tw.land["at"] + 0.05
    ph.cam_done() if ph._cam else None
    tw.tick(ph, anchors=ANCHORS, home=home)
    assert tw.film is None and tw.land is None


def test_replay_20261229_job28_job29(tmp_path, monkeypatch):
    """Replay 12-29 05:21:49 -> 05:24:18: job-28 fill, callout lifts up and settles back down,
    job-29 check starts, done line lifts up and settles back down, job-29 ends -> up."""
    monkeypatch.setenv("HOUSE_POSE_FOLLOWS_GLOBE", "1")
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    home = _setup_home(tmp_path)
    tw, ph, clock, _ = _H._world()
    t0 = NOW
    clock.t = t0

    # 05:21:49 job-28 queued
    _write_job(home, "job-28", "queued", t0)
    _settle_down(tw, ph, clock, home=home)
    assert tw.film in WORKS

    # Callout line goes on air -> lifts up
    _step(tw, ph, clock, 5.0, home=home, busy=True)
    assert tw.land is not None and tw.land["why"] == "on air"
    clock.t = tw.land["at"] + 0.05
    if ph._cam:
        ph.cam_done()
    tw.tick(ph, busy=True, anchors=ANCHORS, home=home)
    assert tw.film is None and tw.land is None

    # Callout ends -> settles off air -> back down (job-28 still running)
    _write_job(home, "job-28", "running", t0)
    _step(tw, ph, clock, 1.5, home=home, busy=False)
    assert tw.want is True and tw.film is None
    _step(tw, ph, clock, T.settle_s() + 0.01, home=home, busy=False)
    assert tw.film in WORKS
    if ph._cam:
        _step(tw, ph, clock, 0.6, home=home, busy=False)

    # job-29 check starts as job-28 finishes; done line lifts up
    _write_job(home, "job-29", "queued", clock.t, kind="judge")
    (home / "jobs" / "job-28.json").unlink()
    _step(tw, ph, clock, 2.0, home=home, busy=True)
    assert tw.land is not None and tw.land["why"] == "on air"
    clock.t = tw.land["at"] + 0.05
    if ph._cam:
        ph.cam_done()
    tw.tick(ph, busy=True, anchors=ANCHORS, home=home)
    assert tw.film is None

    # Done line finishes -> back down while job-29 runs for > 90 s
    _write_job(home, "job-29", "running", clock.t, kind="judge")
    _step(tw, ph, clock, 1.5, home=home, busy=False)
    _step(tw, ph, clock, T.settle_s() + 0.01, home=home, busy=False)
    assert tw.film in WORKS
    if ph._cam:
        _step(tw, ph, clock, 0.6, home=home, busy=False)
    for _ in range(95):
        _step(tw, ph, clock, 1.0, home=home, busy=False)
        assert tw.film in WORKS and tw.land is None

    # 05:24:18 job-29 ends -> lifts up
    (home / "jobs" / "job-29.json").unlink()
    _step(tw, ph, clock, 1.5, home=home, busy=False)
    assert tw.land is not None and tw.land["why"] == "globe clear"


def test_voice_wake_hold_and_thinking_yield(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_POSE_FOLLOWS_GLOBE", "1")
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    home = _setup_home(tmp_path)
    _write_job(home, "job-1", "queued", NOW)
    tw, ph, clock, _ = _H._world()
    clock.t = NOW
    _settle_down(tw, ph, clock, home=home)
    assert tw.film in WORKS

    # Owner voice lifts immediately and holds GLOBE_VOICE_HOLD_S before re-down
    tw.ask_up(ph, "voice", ANCHORS)
    assert tw.land is not None and tw.land["why"] == "voice"
    clock.t = tw.land["at"] + 0.05
    if ph._cam:
        ph.cam_done()
    tw.tick(ph, anchors=ANCHORS, home=home)
    assert tw.film is None and not tw.want  # still inside voice hold
    clock.t += T.GLOBE_VOICE_HOLD_S + 0.1
    tw.tick(ph, anchors=ANCHORS, home=home)
    assert tw.want is True  # hold expired -> may go back down
    _step(tw, ph, clock, T.settle_s() + 0.01, home=home)
    assert tw.film in WORKS
    if ph._cam:
        _step(tw, ph, clock, 0.6, home=home)

    # Wake also holds
    tw.ask_up(ph, "wake", ANCHORS)
    assert tw.land is not None and tw.land["why"] == "wake"
    clock.t = tw.land["at"] + 0.05
    if ph._cam:
        ph.cam_done()
    tw.tick(ph, anchors=ANCHORS, home=home)
    assert tw.film is None and not tw.want

    # Thinking file active during queued job keeps/lifts UP ("globe turn"), then returns DOWN once clear
    clock.t += T.GLOBE_VOICE_HOLD_S + 0.1
    _write_think(home, True, clock.t - 0.5)
    tw._globe_cache.clear()
    tw.tick(ph, anchors=ANCHORS, home=home)
    assert tw.film is None and not tw.want
    _write_think(home, False, clock.t - 0.5)
    _step(tw, ph, clock, 0.3, home=home)
    _step(tw, ph, clock, T.settle_s() + 0.01, home=home)
    assert tw.film in WORKS
    if ph._cam:
        _step(tw, ph, clock, 0.6, home=home)
    _write_think(home, True, clock.t)
    _step(tw, ph, clock, 0.3, home=home)
    assert tw.land is not None and tw.land["why"] == "globe turn"


def test_stall_end_wired_to_voice_in_conductor():
    start = COND.index('        if head == "/v1/stall":')
    end = COND.index('        if head == "/v1/ready":', start)
    block = COND[start:end]
    assert 'if op == "end" and TOOL_WORK_DOWN and tool_work_down.pose_follows_globe_on():' in block
    assert '"barge" in _stall_why or "heard" in _stall_why' in block
    assert '_tool_work_up("voice")' in block


def test_wall_globe_and_globe_tools_agree_across_states(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_WORKING_DOT", "1")
    monkeypatch.delenv("CRISSA_WORKING_DOT_TURN", raising=False)
    monkeypatch.delenv("CRISSA_WORKING_DOT_TOOL_MIN_S", raising=False)
    home = _setup_home(tmp_path)
    cases = [
        ("rest", {}, None, None),
        ("turn", {"on": True, "since": NOW - 1}, None, None),
        ("tool-round", {}, ("running", NOW - 0.5, None), None),
        ("queued-job", {}, None, ("queued", NOW - 2.0)),
        ("running-job", {}, None, ("running", NOW - 5.0)),
        ("stale-mark", {}, ("running", NOW - GT.TOOL_MAX_S_DEFAULT - 5.0, None), None),
        ("ended-floor", {}, ("ended", NOW - 0.5, NOW - 0.42), None),
    ]
    for label, th, tool_spec, job_spec in cases:
        for p in list((home / "jobs").glob("*.json")) + list((home / "run").glob("tool-round.json")):
            p.unlink()
        _reset_wall()
        if tool_spec is not None:
            _write_tool(home, tool_spec[1], ended=tool_spec[2], name="calculate")
        if job_spec is not None:
            _write_job(home, "job-1", job_spec[0], job_spec[1])
        gt = GT.tools_state(home, NOW, tool_min_s=R.tool_min_s())
        sg = R._globe_signs(th, home, NOW, False)
        assert sg["job"] == gt["job"], label
        assert sg["job_id"] == gt["job_id"], label
        assert sg["tool"] == gt["tool"], label
        assert sg["tool_name"] == gt["tool_name"], label
        assert ("tool_mark_stale" in sg["odd"]) == gt["tool_stale"], label


def test_conductor_state_count_and_films_excludes_flourishes():
    assert COND.count("tool_work_down.STATE.") == 4
    tw, ph, _, _ = _H._world()
    got = T.films(ph.seq.graph, "down")
    assert got and set(got) == WORKS
    assert all(ph.seq.graph.role(k) == "loop" for k in got)
    assert "v2-fl-stretch" not in got and "v2-fl-head-tilt" not in got


def test_config_and_docs_present_and_pronoun_free():
    defaults = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert defaults["env"]["HOUSE_POSE_FOLLOWS_GLOBE"] == "1"
    assert "HOUSE_TOOL_WORK_DOWN=1" in defaults["why"]["HOUSE_POSE_FOLLOWS_GLOBE"]
    switches = json.loads((ROOT / "config" / "crissa-switches.json").read_text(encoding="utf-8"))
    names = {r["name"] for r in switches.get("switches", [])} if isinstance(switches.get("switches"), list) else set(switches.get("switches", {}))
    assert "HOUSE_POSE_FOLLOWS_GLOBE" in names
    cdocs = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text(encoding="utf-8"))
    entry = cdocs["env"]["HOUSE_POSE_FOLLOWS_GLOBE"]
    assert "HOUSE_TOOL_WORK_DOWN=1" in entry["what"]
    text = " ".join(str(v) for v in entry.values())
    assert not re.search(r"\b(her|she|hers)\b", text, re.I), text
    cfg_md = (ROOT / "config" / "crissa-public-templates" / "crissa" / "docs" / "CONFIGURATION.md").read_text(encoding="utf-8")
    lines = [ln for ln in cfg_md.splitlines() if "HOUSE_POSE_FOLLOWS_GLOBE" in ln]
    assert lines, "HOUSE_POSE_FOLLOWS_GLOBE missing from CONFIGURATION.md"
    for ln in lines:
        assert not re.search(r"\b(her|she|hers)\b", ln, re.I), ln


def test_ask_hold_and_ask_down_take_ownership_over_globe_clear(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_POSE_FOLLOWS_GLOBE", "1")
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    monkeypatch.setenv("HOUSE_TOOL_WORK_HOLD", "1")
    home = _setup_home(tmp_path)
    _write_job(home, "job-1", "running", NOW)

    # (a) ask_hold() while _globe_down survives globe clear
    tw, ph, clock, _ = _H._world()
    clock.t = NOW
    _settle_down(tw, ph, clock, home=home)
    assert tw.film in WORKS and tw._globe_down is True
    tw.ask_hold("go-to-text")
    assert tw.held is True and tw._globe_down is False
    (home / "jobs" / "job-1.json").unlink()
    _step(tw, ph, clock, 1.5, home=home)
    assert tw.film in WORKS and tw.land is None

    # (b) ask_down() while _globe_down survives globe clear (and refreshes since)
    _write_job(home, "job-2", "running", clock.t)
    tw2, ph2, clock2, _ = _H._world()
    clock2.t = NOW + 10.0
    _settle_down(tw2, ph2, clock2, home=home)
    assert tw2.film in WORKS and tw2._globe_down is True
    clock2.t += 55.0
    res = tw2.ask_down("bridge", "read_document")
    assert res.get("why") == "already down" and tw2._globe_down is False
    assert tw2.since == clock2.t
    (home / "jobs" / "job-2.json").unlink()
    _step(tw2, ph2, clock2, 1.5, home=home)
    assert tw2.film in WORKS and tw2.land is None


def test_voice_and_wake_while_wanting_down_cancel_and_hold(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_POSE_FOLLOWS_GLOBE", "1")
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    home = _setup_home(tmp_path)
    _write_job(home, "job-1", "queued", NOW)
    for why in ("voice", "wake"):
        tw, ph, clock, _ = _H._world()
        clock.t = NOW
        tw.tick(ph, anchors=ANCHORS, home=home)
        assert tw.want is True and tw.film is None and tw._globe_down is True
        tw.ask_up(ph, why, ANCHORS)
        assert tw.want is False and tw._globe_down is False
        clock.t += T.settle_s() + 0.1
        tw.tick(ph, anchors=ANCHORS, home=home)
        assert tw.want is False and tw.film is None  # inside voice hold
        clock.t += T.GLOBE_VOICE_HOLD_S + 0.1
        tw.tick(ph, anchors=ANCHORS, home=home)
        assert tw.want is True  # hold expired


def test_thinking_age_150s_matches_wall_globe_and_keeps_pose_up(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_POSE_FOLLOWS_GLOBE", "1")
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    monkeypatch.setenv("CRISSA_WORKING_DOT", "1")
    home = _setup_home(tmp_path)
    assert GT.THINK_MAX_S_DEFAULT == R.THINK_MAX_S == 180.0
    _write_job(home, "job-1", "queued", NOW)
    _write_think(home, True, NOW - 150.0)
    assert GT.thinking_active(home, NOW) is True
    sg = R._globe_signs({"on": True, "since": NOW - 150.0}, home, NOW, False)
    assert sg["think"] is not None
    tw, ph, clock, _ = _H._world()
    clock.t = NOW
    _settle_down(tw, ph, clock, home=home)
    assert tw.film is None and not tw.want


def test_working_dot_turn_off_ignores_tool_round_but_keeps_jobs(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_POSE_FOLLOWS_GLOBE", "1")
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    monkeypatch.setenv("CRISSA_WORKING_DOT_TURN", "0")
    home = _setup_home(tmp_path)
    _write_tool(home, NOW - 0.1, name="calculate")
    tw, ph, clock, _ = _H._world()
    clock.t = NOW
    _settle_down(tw, ph, clock, home=home)
    assert tw.film is None and not tw.want
    _write_job(home, "job-1", "queued", clock.t)
    tw._globe_cache.clear()
    _settle_down(tw, ph, clock, home=home)
    assert tw.film in WORKS and tw.by == "globe: job-1"


def test_down_refusal_sets_backoff_and_does_not_rearm_immediately(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_POSE_FOLLOWS_GLOBE", "1")
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    home = _setup_home(tmp_path)
    _write_job(home, "job-1", "queued", NOW)
    # Library with no working loops
    clips = {"v2-listen-screen": _H._row(idle=True)}
    tw, ph, clock, _ = _H._world(clips=clips, pools={"v2-listen": ["v2-listen-screen"]})
    clock.t = NOW
    tw.tick(ph, anchors=ANCHORS, home=home)
    assert tw.want is True and tw._globe_down is True
    clock.t += T.settle_s() + 0.01
    tw.tick(ph, anchors=ANCHORS, home=home)
    assert tw.want is False and tw._globe_down is False
    assert tw._globe_backoff_until > clock.t
    # Next tick inside backoff does NOT re-arm
    clock.t += 1.0
    tw.tick(ph, anchors=ANCHORS, home=home)
    assert tw.want is False and tw.film is None
    # After backoff expires, it may try again
    clock.t += T.GLOBE_RETRY_BACKOFF_S + 0.1
    tw.tick(ph, anchors=ANCHORS, home=home)
    assert tw.want is True


def test_globe_disk_reads_run_outside_lock(tmp_path, monkeypatch):
    import threading
    monkeypatch.setenv("HOUSE_POSE_FOLLOWS_GLOBE", "1")
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    home = _setup_home(tmp_path)
    tw, ph, clock, _ = _H._world()
    clock.t = NOW
    held_during_read = []
    real_ts = GT.tools_state

    def spy(*a, **kw):
        res = []
        t = threading.Thread(target=lambda: (res.append(tw.lock.acquire(blocking=False)), res[-1] and tw.lock.release()))
        t.start()
        t.join(2.0)
        held_during_read.append(not (res and res[0]))
        return real_ts(*a, **kw)

    monkeypatch.setattr(GT, "tools_state", spy)
    tw.tick(ph, anchors=ANCHORS, home=home)
    assert held_during_read == [False]
