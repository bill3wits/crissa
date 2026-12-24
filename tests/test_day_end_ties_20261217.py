"""b30 D8's two ties (his 12-17 11:2x: 'did we add the leaving at end of day transition routine? Must tie into init values and
flag for crissa leaves'). 1: her stack starting outside her working day with leaving on starts AWAY (the empty office held;
CRISSA_DAY_END_START_AWAY, report first). 2: ONE away flag, <state home>/away.json, written by the player's room loop, read by
the feed (the browser Wall's status word), presence's lamp (the Control Panel's Security key, the dot, the voice panel) and the
bridge (a turn while away waits for her walk-in; CRISSA_DAY_END_WAKE_WAIT, report first)."""
from __future__ import annotations

import ast
import json
import sys
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "lib", ROOT / "modules" / "presence"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import crissa_day_end as D  # noqa: E402

COND = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
BRIDGE = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
FEED = (ROOT / "scripts" / "voiceonly-home-server.py").read_text(encoding="utf-8")
HIS = {"start": 9, "end": 17, "leaves": True}


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    for k in (D.ENV, D.START_ENV, D.WAKE_ENV, "CRISSA_DAY_END_WAKE_WAIT_S", D.POKE_ENV):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    D._READ.clear()


# ---- the flag -------------------------------------------------------------------------------------------------------
def test_both_ties_are_report_first():
    assert D.start_mode({}) == "report" and D.wake_mode({}) == "report"
    assert D.start_mode({D.START_ENV: "1"}) == "on" and D.wake_mode({D.WAKE_ENV: "0"}) == "off"


def test_the_words():
    assert D.label(HIS) == "Away until 9 am" and D.label({"start": 13}) == "Away until 1 pm"
    assert D.label({"start": 0}) == "Away until 12 am" and D.label(HIS, "phone") == "On the phone"
    assert D.label(HIS, walking="in") == "Coming in" and D.label({}) == "Away"


def test_one_file_written_whole_and_read_back(tmp_path):
    D.write_state(True, why="day", day=HIS, now=1000.0)
    raw = json.loads((tmp_path / "away.json").read_text())
    assert raw["away"] is True and raw["label"] == "Away until 9 am" and raw["why"] == "day"
    assert D.read_state(now=1010.0)["away"] is True
    D.write_state(False, day=HIS, now=1020.0)
    assert D.read_state(now=1021.0) == {"away": False}


def test_a_stale_or_missing_or_bad_flag_reads_here(tmp_path):
    assert D.read_state(now=1.0) == {"away": False}
    D.write_state(True, why="day", day=HIS, now=1000.0)
    assert D.read_state(now=1000.0 + D.STALE_S + 1) == {"away": False, "stale": True}   # a dead player: she reads as here
    (tmp_path / "away.json").write_text("{nope")
    D._READ.clear()
    assert D.read_state(now=1.0) == {"away": False}


# ---- the player -----------------------------------------------------------------------------------------------------
def _lift(names, ns):
    def named(n):
        if isinstance(n, ast.FunctionDef):
            return n.name in names
        if isinstance(n, ast.AnnAssign):
            return getattr(n.target, "id", None) in names
        return isinstance(n, ast.Assign) and any(getattr(t, "id", None) in names for t in n.targets)
    nodes = [n for n in ast.parse(COND).body if named(n)]
    assert len(nodes) == len(names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "house-conductor.py", "exec"), ns)  # noqa: S102
    return ns


def _start(monkeypatch, *, hour, day=HIS, needed=False, office="v2-walk-in"):
    prefs = types.ModuleType("house_wall_prefs")
    prefs.work_day = lambda: dict(day)
    monkeypatch.setitem(sys.modules, "house_wall_prefs", prefs)
    init = types.SimpleNamespace(needed=lambda: needed, boot_office_key=lambda clips, resolve=None: office)
    fake_time = types.SimpleNamespace(localtime=lambda *a: types.SimpleNamespace(tm_hour=hour), time=time.time)
    ns = _lift({"DAY_START", "_day_start_away"}, {"crissa_day_end": D, "crissa_init": init, "time": fake_time})
    seq = types.SimpleNamespace(graph=types.SimpleNamespace(resolve=lambda k: k))
    return ns, ns["_day_start_away"]({}, seq)


def test_tie1_report_only_says_it_would(monkeypatch):
    ns, k = _start(monkeypatch, hour=20)
    assert k == "" and ns["DAY_START"]["away"] is False and "would start away" in ns["DAY_START"]["would"]


def test_tie1_on_outside_the_day_starts_on_the_empty_office(monkeypatch):
    monkeypatch.setenv(D.START_ENV, "1")
    ns, k = _start(monkeypatch, hour=20)
    assert k == "v2-walk-in" and ns["DAY_START"]["away"] is True and ns["DAY_START"]["day"] == HIS


@pytest.mark.parametrize("kw", [dict(hour=10), dict(hour=20, day=dict(HIS, leaves=False)), dict(hour=20, needed=True)])
def test_tie1_inside_the_day_leaving_off_or_setup_start_as_before(monkeypatch, kw):
    monkeypatch.setenv(D.START_ENV, "1")
    ns, k = _start(monkeypatch, **kw)
    assert k == "" and ns["DAY_START"]["away"] is False and ns["DAY_START"]["would"] == ""


def test_tie1_d8_off_or_no_office_film_starts_as_before(monkeypatch):
    monkeypatch.setenv(D.START_ENV, "1")
    monkeypatch.setenv(D.ENV, "0")
    assert _start(monkeypatch, hour=20)[1] == ""
    monkeypatch.delenv(D.ENV)
    ns, k = _start(monkeypatch, hour=20, office="")
    assert k == "" and ns["DAY_START"]["away"] is False and "no office film" in ns["DAY_START"]["would"]


def test_the_room_loop_writes_the_flag(tmp_path):
    ns = _lift({"_day_state"}, {"crissa_day_end": D, "time": time})
    room, st = types.SimpleNamespace(out=True), {"why": "day"}
    ns["_day_state"](room, st, HIS, now=1000.0)
    assert D.read_state(now=1001.0)["label"] == "Away until 9 am"
    room.out = False
    ns["_day_state"](room, st, HIS, walking="in", now=1002.0)        # walking in: still away, 'Coming in'
    assert D.read_state(now=1003.0)["label"] == "Coming in"
    ns["_day_state"](room, st, HIS, now=1004.0)                      # in: here
    assert D.read_state(now=1005.0) == {"away": False}


def test_the_player_is_wired():
    loop = ast.get_source_segment(COND, next(n for n in ast.parse(COND).body
                                             if isinstance(n, ast.FunctionDef) and n.name == "_phone_room_loop"))
    assert 'if DAY_START.get("away"):' in loop and 'room.out, room.how = True, "started away"' in loop
    assert loop.count("_day_state(room, day_st") >= 4                # start, refresh, each change, the walk-in's end
    assert "k2 = _day_start_away(clips, seq)" in COND and 'if rest == phone_home:' in COND


# ---- the readers ----------------------------------------------------------------------------------------------------
def test_the_lamp_says_away_beside_the_room(tmp_path):
    from crissa_presence import visit_lamp as VL
    assert VL.away_now(home=tmp_path) == {"away": False, "label": ""}
    D.write_state(True, why="day", day=HIS, now=time.time())
    assert VL.away_now(home=tmp_path) == {"away": True, "label": "Away until 9 am"}
    assert VL.away_now(now=time.time() + 999, home=tmp_path)["away"] is False
    src = (ROOT / "modules" / "presence" / "crissa_presence" / "visit_lamp.py").read_text()
    assert '"away": away,' in src and '(away["label"] + ".") if away["away"]' in src


def test_the_feed_the_wall_and_the_panel_read_it():
    assert 'house["day"] = {"away": bool(_d.get("away"))' in FEED
    wall = (ROOT / "display" / "voiceonly-home.html").read_text()
    assert "var dayAway = !!(h.day && h.day.away), mk0 = mk;" in wall and "String(h.day.label)" in wall
    assert 'var canArm = von && (mk0==="attending"' in wall           # the arm key is as before
    assert "info.away && info.away.away && info.away.label" in (ROOT / "display" / "crissa-panel.html").read_text()


def _bridge_ns(rows, posts=None):
    want = {"_DAY_POKED", "_day_poke", "_day_away_wait"}
    nodes = [n for n in ast.parse(BRIDGE).body if (isinstance(n, ast.FunctionDef) and n.name in want) or
             (isinstance(n, ast.AnnAssign) and getattr(n.target, "id", None) in want)]
    assert len(nodes) == 3
    import threading

    class _T:                                   # the poke's thread runs at once in a test
        def __init__(self, target, **_k):
            self.t = target

        def start(self):
            self.t()
    ns = {"time": time, "_log": rows.append, "_PLAYER": "http://player", "threading": types.SimpleNamespace(Thread=_T),
          "_post_json": lambda url, body, timeout=None: (posts if posts is not None else []).append((url, body))}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "ear_bridge.py", "exec"), ns)  # noqa: S102
    return ns


def _wait_fn(rows, posts=None):
    return _bridge_ns(rows, posts)["_day_away_wait"]


def test_the_bridge_report_says_it_would_wait():
    rows = []
    _wait_fn(rows)("hello", "bau", False, False)
    assert rows == []                                                 # here: nothing
    D.write_state(True, why="day", day=HIS)
    _wait_fn(rows)("hello", "bau", False, False)
    _wait_fn(rows)("hello", "bau", True, False)
    away = [r for r in rows if r["event"] == "day_away"]
    assert [r["state"] for r in away] == ["would_wait", "typed_no_wait"] and away[0]["label"] == "Away until 9 am"
    pokes = [r["state"] for r in rows if r["event"] == "day_poke"]   # (each _wait_fn is a fresh bridge: its gap starts anew)
    assert pokes and set(pokes) == {"would_poke"}


def test_the_bridge_on_waits_for_her_walk_in_at_most_the_cap(monkeypatch):
    monkeypatch.setenv(D.WAKE_ENV, "1")
    monkeypatch.setenv("CRISSA_DAY_END_WAKE_WAIT_S", "0.6")
    rows = []
    D.write_state(True, why="day", day=HIS)
    t0 = time.time()
    _wait_fn(rows)("hello", "bau", False, False)
    away = [r for r in rows if r["event"] == "day_away"]
    assert 0.5 < time.time() - t0 < 2.0 and away[0]["state"] == "waited" and away[0]["here"] is False
    D.write_state(False, day=HIS)
    rows.clear()
    _wait_fn(rows)("hello", "bau", False, False)
    assert [r for r in rows if r["event"] == "day_away"] == []


def test_the_bridge_waits_at_dispatch_before_the_turn_is_logged():
    d = BRIDGE.split("def dispatch(", 1)[1].split("\ndef ", 1)[0]
    assert d.index("_day_away_wait(user, level, typed, resume)") < d.index('"event": "dispatch"')


# ---- the poke (b30 12-17, after D8 + ties went on his Wall) ------------------------------------------------------------
def test_the_poke_is_report_first_and_says_it_would(monkeypatch):
    rows, posts = [], []
    ns = _bridge_ns(rows, posts)
    ns["_day_poke"]("wake")
    assert rows == [] and posts == []                                  # here: nothing
    D.write_state(True, why="day", day=HIS)
    ns["_day_poke"]("wake")
    ns["_day_poke"]("turn")                                            # within POKE_GAP_S: once
    assert [r["state"] for r in rows] == ["would_poke"] and posts == []


def test_on_her_wake_word_or_a_typed_turn_calls_her_in_at_once(monkeypatch):
    monkeypatch.setenv(D.POKE_ENV, "1")
    rows, posts = [], []
    ns = _bridge_ns(rows, posts)
    D.write_state(True, why="day", day=HIS)
    ns["_day_poke"]("wake")
    assert posts == [("http://player/v1/day/poke", {"by": "wake"})] and rows[-1]["state"] == "poked"
    rows.clear(); posts.clear()
    ns["_DAY_POKED"]["at"] = 0.0
    ns["_day_away_wait"]("hello", "bau", True, False)                  # typed: poked; the wait is report: a row says it
    assert posts and posts[0][1] == {"by": "typed"}
    assert [r["state"] for r in rows if r["event"] == "day_away"] == ["would_wait"]


def test_a_phone_call_a_walk_in_or_off_is_never_poked(monkeypatch):
    monkeypatch.setenv(D.POKE_ENV, "1")
    rows, posts = [], []
    ns = _bridge_ns(rows, posts)
    D.write_state(True, why="phone", day=HIS)
    ns["_day_poke"]("wake")
    D.write_state(True, why="day", walking="in", day=HIS)
    ns["_day_poke"]("wake")
    monkeypatch.setenv(D.POKE_ENV, "0")
    D.write_state(True, why="day", day=HIS)
    ns["_day_poke"]("wake")
    assert posts == [] and rows == []


def test_the_player_takes_the_poke_as_someone_spoke(monkeypatch):
    ns, asks = _ns_wants(monkeypatch)
    st = {"active": 1000.0, "asked": 0.0}
    assert ns["_day_end_wants_out"](st, 1000.0 + 601)[0] is True      # quiet after hours: out
    ns["DAY_POKE"]["at"] = 1700.0
    assert ns["_day_end_wants_out"](st, 1701.0)[0] is False and st["active"] == 1700.0
    route = COND.split('if head.rstrip("/") == "/v1/day/poke":', 1)[1][:600]
    assert "_peer_is_loopback(self.client_address)" in route and "DAY_POKE.update(at=time.time()" in route


def test_the_bridge_pokes_at_the_wake_and_a_typed_turn_only():
    wake = BRIDGE.split('_name_taken(text, "wake", t.get("person_id"))', 1)[1][:200]
    assert '_day_poke("wake")' in wake
    w = BRIDGE.split("def _day_away_wait(", 1)[1].split("\ndef ", 1)[0]
    assert 'if typed and level != "silent":\n            _day_poke("typed")' in w


def test_a_spoken_turn_without_the_wake_word_is_not_poked(monkeypatch):
    monkeypatch.setenv(D.POKE_ENV, "1")
    rows, posts = [], []
    D.write_state(True, why="day", day=HIS)
    _wait_fn(rows, posts)("so what about tomorrow", "bau", False, False)   # spoken, no wake: the room's own 5 s ask
    assert posts == [] and [r["event"] for r in rows] == ["day_away"]


def _ns_wants(monkeypatch, hour=18):
    prefs = types.ModuleType("house_wall_prefs")
    prefs.work_day = lambda: dict(HIS)
    monkeypatch.setitem(sys.modules, "house_wall_prefs", prefs)
    asks = []
    fake_time = types.SimpleNamespace(localtime=lambda t: types.SimpleNamespace(tm_hour=hour), time=time.time)
    ns = _lift({"DAY_POKE", "_day_end_wants_out"}, {"crissa_day_end": D, "time": fake_time, "_render_on_air": lambda: "",
                                                     "_mic_busy": lambda s: asks.append(s)})
    return ns, asks


# (b30 12-18, his 'should bring her back for wake word'): out for the day, stray room speech no longer walks her in
def test_back_by_defaults_follow_the_poke():
    assert D.back_by({}) == "speech"
    assert D.back_by({D.POKE_ENV: "1"}) == "wake"
    assert D.back_by({D.POKE_ENV: "1", D.BACK_ENV: "speech"}) == "speech"
    assert D.back_by({D.BACK_ENV: "wake"}) == "wake"


def _ns_busy(monkeypatch):
    ns, asks = _ns_wants(monkeypatch)
    ns["_mic_busy"] = lambda s: asks.append(s) or True          # the ear says someone spoke
    return ns, asks


def test_out_for_the_day_room_speech_does_not_walk_her_in(monkeypatch):
    monkeypatch.setenv(D.POKE_ENV, "1")
    ns, asks = _ns_busy(monkeypatch)
    st = {"active": 1000.0, "asked": 0.0}
    assert ns["_day_end_wants_out"](st, 1000.0 + 601, True)[0] is True and asks == []     # out: the ear is not asked
    ns["DAY_POKE"]["at"] = 1700.0                                                           # her wake word
    assert ns["_day_end_wants_out"](st, 1701.0, True)[0] is False and st["active"] == 1700.0


def test_in_after_hours_speech_still_keeps_her(monkeypatch):
    monkeypatch.setenv(D.POKE_ENV, "1")
    ns, asks = _ns_busy(monkeypatch)
    st = {"active": 1000.0, "asked": 0.0}
    assert ns["_day_end_wants_out"](st, 1000.0 + 601, False)[0] is False and asks          # a talk finishes first


def test_poke_off_keeps_the_old_rule(monkeypatch):
    monkeypatch.delenv(D.POKE_ENV, raising=False)
    monkeypatch.delenv(D.BACK_ENV, raising=False)
    ns, asks = _ns_busy(monkeypatch)
    st = {"active": 1000.0, "asked": 0.0}
    assert ns["_day_end_wants_out"](st, 1000.0 + 601, True)[0] is False and asks          # nothing else could call her in
