"""Build 29 part I-3: the Lift row (Smooth | Fast) and her first word waiting for her head (2026-12-12).

Smooth = the filmed rise + her first sound waits until the player says the head is above the up bar, at most the rise's cap (2.0 s).
Fast = today's quick fade, the voice at once. One key ("lift") in the Priority row's file, read live; an environment switch wins."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("LIFT_TEST_ROOT") or Path(__file__).resolve().parents[1])
sys.path[:0] = [str(ROOT / "lib"), str(ROOT / "scripts")]

import work_return_beat as wrb  # noqa: E402


@pytest.fixture
def prefs(tmp_path, monkeypatch):
    p = tmp_path / "prefs.json"
    monkeypatch.setenv("HOUSE_FACE_FIRST_PRIORITY_FILE", str(p))
    for k in ("HOUSE_WORK_RETURN_RISE", "HOUSE_WORK_RETURN_RISE_HOLD"):
        monkeypatch.delenv(k, raising=False)
    wrb._PREFS_CACHE.clear()
    return p


def test_default_is_smooth_and_unreadable_is_smooth(prefs):
    assert wrb.lift_pref() == "smooth" and wrb.rise_on() and wrb.hold_on()
    prefs.write_text("{not json")
    assert wrb.lift_pref() == "smooth"


def test_fast_turns_the_rise_and_the_hold_off_live(prefs):
    prefs.write_text(json.dumps({"lift": "fast"}))
    assert wrb.lift_pref() == "fast" and not wrb.rise_on() and not wrb.hold_on()
    prefs.write_text(json.dumps({"lift": "smooth", "priority": "tasks"}))     # a change of the file is read at once, no restart
    assert wrb.rise_on() and wrb.hold_on()


def test_environment_switch_wins_over_the_row(prefs, monkeypatch):
    prefs.write_text(json.dumps({"lift": "fast"}))
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "1")
    assert wrb.rise_pinned() and wrb.rise_on() and wrb.hold_on()
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE_HOLD", "0")
    assert wrb.rise_on() and not wrb.hold_on()
    prefs.write_text(json.dumps({"lift": "smooth"}))
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "0")
    assert not wrb.rise_on() and not wrb.hold_on()


def test_an_explicit_env_dict_stays_pure(prefs):
    assert wrb.rise_on({}) is False and wrb.rise_on({"HOUSE_WORK_RETURN_RISE": "1"}) is True
    assert wrb.hold_on({"HOUSE_WORK_RETURN_RISE": "1"}) and not wrb.hold_on({"HOUSE_WORK_RETURN_RISE": "1", "HOUSE_WORK_RETURN_RISE_HOLD": "off"})


# ---- the menu rows ------------------------------------------------------------------------------------------------------

def test_menu_action_writes_the_key_and_keeps_the_others(tmp_path, monkeypatch):
    import crissa_menu_v2 as m
    monkeypatch.setattr(m, "on", lambda *a, **k: True)
    p = tmp_path / "prefs.json"
    p.write_text(json.dumps({"priority": "tasks", "flourish_pct": 20}))
    monkeypatch.setattr(m, "prefs_path", lambda home=None: p)
    assert "lift" in m.ACTIONS
    assert m.act("lift", {"value": "fast"})["ok"]
    assert json.loads(p.read_text()) == {"priority": "tasks", "flourish_pct": 20, "lift": "fast"}
    assert not m.act("lift", {"value": "slow"})["ok"]
    v = m.view()
    assert v["lift"] == "fast" and v["lift_fixed"] == ""
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "1")
    assert m.view()["lift_fixed"] == "on"


def test_the_glass_row_is_built_like_priority(tmp_path, monkeypatch):
    import wall_qt_menu_v2 as q
    p = tmp_path / "p.json"
    monkeypatch.setenv("HOUSE_FACE_FIRST_PRIORITY_FILE", str(p))
    monkeypatch.delenv("HOUSE_WORK_RETURN_RISE", raising=False)
    assert q.ff_read(p)["lift"] == "smooth"
    assert q.ff_write("lift", "fast", p)["lift"] == "fast"
    assert q.ff_write("lift", "bogus", p)["lift"] == "smooth"
    assert json.loads(p.read_text())["lift"] == "smooth"
    src = (ROOT / "lib" / "wall_qt_menu_v2.py").read_text()
    for text in (q.FF_TIP_LIFT_SMOOTH, q.FF_TIP_LIFT_FAST, q.FF_TIP_LIFT_FIXED):
        low = text.lower()
        assert " she " not in " " + low + " " and " her " not in " " + low + " "
    assert 'label": "Look up"' in src and 'kind == "lift"' in src


def test_house_wall_prefs_carries_the_key_through():
    import house_wall_prefs
    assert "lift" in house_wall_prefs.PASSTHROUGH


# ---- the hold in house-speak ----------------------------------------------------------------------------------------------

def _speak():
    spec = importlib.util.spec_from_file_location("hs_lift_probe", ROOT / "scripts" / "house-speak.py")
    m = importlib.util.module_from_spec(spec)
    old = sys.argv
    sys.argv = ["house-speak.py"]
    try:
        spec.loader.exec_module(m)
    finally:
        sys.argv = old
    return m


@pytest.fixture
def hs(prefs, monkeypatch):
    for k in ("HOUSE_SPEAK_PIECE", "HOUSE_CONDUCTOR_ROLE", "HOUSE_SPEECH_HOLD_CHILD", "HOUSE_SPEAK_LIFT_HOLD", "HOUSE_SPEAK_VOICE_OVER"):
        monkeypatch.delenv(k, raising=False)
    m = _speak()
    m._LIFT_HOLD["done"] = False
    m._NOT_BEFORE = 0.0
    return m


class Clock:
    def __init__(self):
        self.t = 100.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def test_waits_until_the_head_is_up(hs):
    c, calls = Clock(), []

    def get(lead=None):
        calls.append(c.t)
        return {"hold": c.t < 100.5}
    w = hs.lift_hold(get=get, sleep=c.sleep, now=c.now)
    assert 0.5 <= w < 0.6 and len(calls) > 5


def test_cap_is_the_rises_own_two_seconds(hs):
    c = Clock()
    w = hs.lift_hold(get=lambda lead=None: {"hold": True}, sleep=c.sleep, now=c.now)
    assert 2.0 <= w < 2.1


def test_no_wait_when_the_head_is_up_and_one_ask_only(hs):
    c, n = Clock(), [0]

    def get(lead=None):
        n[0] += 1
        return {"hold": False}
    assert hs.lift_hold(get=get, sleep=c.sleep, now=c.now) == 0.0 and n[0] == 1
    assert hs.lift_hold(get=lambda lead=None: {"hold": True}, sleep=c.sleep, now=c.now) == 0.0      # only the first piece, once per process


def test_fast_and_switches_never_wait(hs, prefs, monkeypatch):
    c = Clock()
    prefs.write_text(json.dumps({"lift": "fast"}))
    assert hs.lift_hold(get=lambda lead=None: {"hold": True}, sleep=c.sleep, now=c.now) == 0.0
    prefs.write_text(json.dumps({"lift": "smooth"}))
    hs._LIFT_HOLD["done"] = False
    monkeypatch.setenv("HOUSE_SPEAK_LIFT_HOLD", "0")
    assert hs.lift_hold(get=lambda lead=None: {"hold": True}, sleep=c.sleep, now=c.now) == 0.0
    monkeypatch.delenv("HOUSE_SPEAK_LIFT_HOLD")
    hs._LIFT_HOLD["done"] = False
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE_HOLD", "0")
    assert hs.lift_hold(get=lambda lead=None: {"hold": True}, sleep=c.sleep, now=c.now) == 0.0


def test_lean_in_line_voice_over_later_pieces_and_benches_never_wait(hs, monkeypatch):
    c = Clock()
    hs._NOT_BEFORE = 5.0
    assert hs.lift_hold(get=lambda lead=None: {"hold": True}, sleep=c.sleep, now=c.now) == 0.0
    hs._NOT_BEFORE = 0.0
    monkeypatch.setenv("HOUSE_SPEAK_PIECE", "2/3")
    assert hs.lift_hold(get=lambda lead=None: {"hold": True}, sleep=c.sleep, now=c.now) == 0.0
    monkeypatch.setenv("HOUSE_SPEAK_PIECE", "1/3")
    assert hs.lift_hold(get=lambda lead=None: {"hold": True}, sleep=c.sleep, now=c.now) >= 2.0
    hs._LIFT_HOLD["done"] = False
    monkeypatch.setenv("HOUSE_CONDUCTOR_ROLE", "bench")
    assert hs.lift_hold(get=lambda lead=None: {"hold": True}, sleep=c.sleep, now=c.now) == 0.0
    monkeypatch.delenv("HOUSE_CONDUCTOR_ROLE")
    hs.VOICE_OVER = True
    assert hs.lift_hold(get=lambda lead=None: {"hold": True}, sleep=c.sleep, now=c.now) == 0.0


def test_a_broken_player_never_holds_her_voice(hs):
    c = Clock()

    def get(lead=None):
        raise OSError("down")
    assert hs.lift_hold(get=get, sleep=c.sleep, now=c.now) == 0.0


# ---- the player's answer --------------------------------------------------------------------------------------------------

def _conductor_fn():
    """_lift_hold_state cut out of the conductor's source and run against stand-ins (the module itself paints and binds ports)."""
    import ast
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    node = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "_lift_hold_state")
    import time as _t
    ns = {"os": __import__("os"), "STATE": {}, "work_return_beat": wrb, "IS_BENCH": False, "time": _t, "CLIP_FPS": 24.0, "_work_rise_early": lambda ph, who: ph.began,
          "_knees_move_hold": lambda ph, line, lead, fed=None: None}          # (12-14) the pending knees move has its own tests (test_knees_move_at_piece_20261214)
    exec(compile(ast.Module([node], []), "cond", "exec"), ns)
    return ns


FIX = json.loads((Path(__file__).resolve().parent / "fixtures" / "v2-work-down-head-poses-20261212.json").read_text())["frames"]
PITCH = [f["pose"][0] for f in FIX]            # the real head track of v2-work-down, 259 frames, 24 fps


class _Lib:
    def tilt(self, key):
        return PITCH


class _Ph:
    """A playhead on the real v2-work-down track. `early` is the conductor's _work_rise_early: it plans the rise on the real track, jumps to frame j
    and marks the rise under way, as _work_rise does."""
    def __init__(self, i, key="v2-work-down", can_rise=True):
        self.key, self.i, self.lib, self.can_rise = key, i, _Lib(), can_rise
        self._rise_run = None
        self.began = []
        self.lifted = []

    def early(self, ph, who):
        import time as _t
        if not self.can_rise:
            return False
        plan = wrb.rise_plan(FIX, int(self.i), 24.0, n_frames=len(FIX))
        if plan is None:
            return False
        self.began.append((int(self.i), int(plan["j"])))
        if plan["jump"]:
            self.i = int(plan["j"])
        self._rise_run = {"key": self.key, "until": _t.time() + float(plan["seam_s"]) + 1.0}
        return True


def _state(ph, lead=None):
    ns = _conductor_fn()
    ns["_work_rise_early"] = ph.early if ph is not None else None
    ns["_lift_up_now"] = (lambda p: (p.lifted.append(int(p.i)) or True)) if ph is not None else None
    return ns["_lift_hold_state"](ph, lead)


def test_the_foremans_take_speak_asked_at_f56_holds_for_the_head_at_the_rises_frame(prefs, capsys):
    """06:57 on his Wall: the speak road asked while she stood at f56 (tilt -17.4, below the bar). The rise puts her at f210 (-18.9), still below
    the bar: the answer is hold=True, the rise is begun at the ask, and the log line says why."""
    ph = _Ph(56)
    out = _state(ph)
    assert out["hold"] is True and ph.began == [(56, 210)] and ph.i == 210 and out["pitch"] < -10
    line = [x for x in capsys.readouterr().out.splitlines() if x.startswith("[lift-hold]")]
    assert line and "hold=True" in line[0] and "frame 210" in line[0] and "bar -10" in line[0]


@pytest.mark.parametrize("i", [100, 150, 200])
def test_deep_bow_begins_the_rise_and_holds(prefs, i):
    ph = _Ph(i)
    out = _state(ph)
    assert out["hold"] is True and ph.began and PITCH[ph.i] < -10


@pytest.mark.parametrize("i", [0, 10, 235, 258])
def test_head_already_above_the_bar_never_holds_and_begins_no_rise(prefs, i):
    ph = _Ph(i)
    out = _state(ph)
    assert out["hold"] is False and out["why"] == "head is up" and ph.began == []


def test_inside_the_films_own_rise_holds_until_the_bar_then_releases(prefs):
    ph = _Ph(215)                                        # a rise already begun by an earlier signal (ask / announce)
    import time as _t
    ph._rise_run = {"key": "v2-work-down", "until": _t.time() + 2.0}
    ns = _conductor_fn()
    ns["_work_rise_early"] = lambda p, w: pytest.fail("a rise is under way: no second begin")
    ns["_lift_up_now"] = lambda p: True
    f = ns["_lift_hold_state"]
    assert f(ph)["hold"] is True                         # f215 is -17.3
    ph.i = 224
    assert f(ph)["hold"] is True                         # f224 is -11.3
    ph.i = 226
    assert f(ph)["hold"] is False and f(ph)["why"] == "head is up"


def test_never_a_hold_without_a_rise(prefs):
    ph = _Ph(56, can_rise=False)
    out = _state(ph)
    assert out["hold"] is False and out["why"] == "no rise to wait for" and ph.began == []


def test_other_clips_and_fast_never_hold_and_say_nothing(prefs, capsys):
    assert _state(_Ph(56, key="v2-listen"))["hold"] is False
    assert _state(None)["hold"] is False
    prefs.write_text(json.dumps({"lift": "fast"}))
    wrb._PREFS_CACHE.clear()
    assert _state(_Ph(56))["why"] == "off"
    assert "[lift-hold]" not in capsys.readouterr().out


def test_the_row_is_read_from_either_prefs_file(tmp_path, monkeypatch):
    """His unit pins HOUSE_FACE_FIRST_PRIORITY_FILE (one file) while the player's menu route writes the wall prefs file: the newest that holds the key wins."""
    import time as _t, types
    pf, wp = tmp_path / "ff.json", tmp_path / "wall.json"
    pf.write_text(json.dumps({"priority": "speech"}))
    monkeypatch.setenv("HOUSE_FACE_FIRST_PRIORITY_FILE", str(pf))
    monkeypatch.setitem(sys.modules, "house_wall_prefs", types.SimpleNamespace(PATH=str(wp)))
    wrb._PREFS_CACHE.clear()
    assert wrb.lift_pref() == "smooth"
    wp.write_text(json.dumps({"lift": "fast"}))
    assert wrb.lift_pref() == "fast"
    _t.sleep(0.01)
    pf.write_text(json.dumps({"lift": "smooth"}))
    assert wrb.lift_pref() == "smooth"


def test_the_route_exists_and_adds_no_conductor_global():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'head == "/v1/lift-hold"' in src
    import re
    assert not re.search(r"^HOUSE_LIFT|^LIFT_[A-Z_]+ *=", src, re.M)      # a new uppercase global would re-key the tile store


def test_foremans_07_04_take_the_ask_is_the_last_gate_and_finds_her_bowed(prefs):
    """07:04: the first gate asked at f16 (head up, no wait), her sound then waited ~1.2 s for its first pictures and the air signal found her at f45,
    where the rise put her at a frame below the bar. The ask now comes after that wait: at f45 (tilt -13) it answers hold=True and begins the rise."""
    ph = _Ph(45)
    out = _state(ph)
    assert out["hold"] is True and ph.began and PITCH[ph.i] < -10


def test_head_about_to_bow_holds_then_the_rise_begins_when_it_has(prefs):
    ph = _Ph(35)                                          # f35 is -3.4: up now, below the bar inside her sound's own lead
    ns = _conductor_fn()
    ns["_work_rise_early"] = ph.early
    ns["_lift_up_now"] = lambda p: True
    f = ns["_lift_hold_state"]
    out = f(ph)
    assert out["hold"] is True and "about to bow" in out["why"] and ph.began == []        # no rise yet: nothing to rise from
    ph.i = 46                                             # the film has bowed (poll 0.04 s later or so)
    assert f(ph)["hold"] is True and ph.began and PITCH[ph.i] < -10                        # now the rise begins and the hold goes on
    ph.i = 226
    assert f(ph)["hold"] is False


def test_the_hold_sits_at_the_last_gate_after_the_wait_for_the_first_pictures():
    src = (ROOT / "scripts" / "house-speak.py").read_text()
    wr = src[src.index("def _wait_release() -> None:"):src.index("RETIME_MIN_S")]
    assert "lift_hold()" not in wr.replace("lift_hold's callers", "")        # no longer at the release gate
    stream = src[src.index("_wait_drawn(prep)                                    # (a2) her first pictures drawn"):]
    first = stream.index("lift_hold(lead_s=_lead_plan)")
    assert first < stream.index("air_at = time.time() + LEAD_SILENCE_MS") and first > 0
    assert "if pc is not None and ALIGN_FIRST_WAIT_S > 0:" in stream[:first]         # after the first-sentence stamp wait too
    assert "lift_hold(lead_s=_lead_plan)" in stream[:first + 40] or "lift_hold(lead_s=_lead_plan)" in stream
    assert "prep.schedule(air_at - sheet_lead_s())" in stream[first:]                 # the drawing is scheduled AFTER the hold, from the air time taken after it
    assert src.count("lift_hold(lead_s=") >= 3                                         # stream, buffered, chunks roads: each names its planned lead


# ---- 07:08: the ask carries the seconds to her first sound; the player answers for where the head will be THEN ----------------------

def test_foremans_07_08_take_ask_at_f15_with_1_16_s_to_the_sound(prefs):
    """f15 is head up (-3.9) but the clip bows (bar crossed ~f42) 1.1 s later: with 1.16 s to her sound she is taken up now, no hold. Fails on the
    previous code (it asked with no lead, answered 'head is up' and left her to bow)."""
    ph = _Ph(15)
    out = _state(ph, 1.16)
    assert out["hold"] is False and ph.lifted == [15] and ph.began == [] and "taken to the listen loop" in out["why"]


def test_earlier_takes_f16_and_f56_with_a_lead(prefs):
    ph = _Ph(16)
    out = _state(ph, 1.2)
    assert out["hold"] is False and ph.lifted == [16]
    ph = _Ph(56)                                           # bowed: the rise begins at the ask (f56 -> f210) and crosses the bar 0.6 s later
    out = _state(ph, 1.16)
    assert out["hold"] is False and ph.began == [(56, 210)] and "above the bar before her sound" in out["why"]


def test_a_lead_shorter_than_the_rise_needs_holds_the_remainder(prefs):
    ph = _Ph(56)
    out = _state(ph, 0.2)                                   # the bar is crossed 15 frames (0.625 s) after f210: 0.425 s still to wait
    assert out["hold"] is True and 0.40 < out["wait_s"] < 0.45
    ph = _Ph(56)
    assert _state(ph, 0.0)["hold"] is True and 0.6 < _state(_Ph(56), 0.0)["wait_s"] < 0.65
    # the cap stays the rise's own number
    assert out["max_s"] == wrb.rise_max_s() == 2.0


def test_head_up_through_the_whole_lead_means_no_rise_and_no_hold(prefs):
    ph = _Ph(0)                                             # f0..f20 are above the bar
    out = _state(ph, 0.5)
    assert out["hold"] is False and ph.began == [] and ph.lifted == [] and "through the lead" in out["why"]
    ph = _Ph(235)
    out = _state(ph, 1.2)
    assert out["hold"] is False and ph.began == [] and ph.lifted == []


def test_the_rise_in_progress_waits_only_for_what_is_left_of_the_lead(prefs):
    import time as _t
    ph = _Ph(215)
    ph._rise_run = {"key": "v2-work-down", "until": _t.time() + 2.0}
    ns = _conductor_fn()
    ns["_work_rise_early"] = lambda p, w: pytest.fail("a rise is under way")
    ns["_lift_up_now"] = lambda p: pytest.fail("a rise is under way")
    f = ns["_lift_hold_state"]
    assert f(ph, 1.0)["hold"] is False                      # 10 frames (0.42 s) to the bar < 1.0 s
    assert f(ph, 0.1)["hold"] is True                       # 0.32 s remain


def test_the_asks_are_in_order_start_arm_then_last_gate_and_every_road_names_its_lead():
    src = (ROOT / "scripts" / "house-speak.py").read_text()
    m = src[src.index("def main("):]
    arm, prime, loop = m.index("lift_arm(args.not_before)"), m.index("prime_sheet_lead()"), m.index("prime_flashhead_lead()")
    assert arm < prime < loop                                # the head is taken up before the player's loop clock is read for the drawing's aim
    assert "loop_start_fields" not in m[:arm]
    assert "?lead=" in src and "def lift_arm" in src


def test_arm_never_waits_and_hold_polls_with_the_lead_shrinking(hs):
    c, leads = Clock(), []

    def get(lead=None):
        leads.append(lead)
        return {"hold": lead is not None and lead > 0.3}
    w = hs.lift_hold(get=get, sleep=c.sleep, now=c.now, lead_s=0.5)
    assert 0.19 < w < 0.3 and leads[0] == 0.5 and leads[-1] <= 0.3 and leads == sorted(leads, reverse=True)
    hs._LIFT_HOLD["done"] = False
    seen = []
    assert hs.lift_arm(get=lambda lead=None: seen.append(lead) or {"hold": True, "why": "x"}) and len(seen) == 1 and hs._LIFT_HOLD["done"] is False
    assert hs.lift_arm(not_before=2.0, get=lambda lead=None: seen.append(lead)) is False
