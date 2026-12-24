"""b30 D8: she leaves at the day's end (the trigger only; the formal walks already ship). The working day lives in the Wall's
prefs (work_start, work_end, leaves_at_end; the User's: 9 to 17, on); lib/crissa_day_end decides, the player's room loop
(the phone's walk-out / empty office / walk-in road) plays."""
from __future__ import annotations

import ast
import sys
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_day_end as D  # noqa: E402

COND = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
HIS = {"start": 9, "end": 17, "leaves": True}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv(D.ENV, raising=False)
    monkeypatch.delenv(D.QUIET_ENV, raising=False)


def test_on_by_default_and_the_quiet_is_ten_minutes():
    assert D.on({}) is True and D.on({D.ENV: "0"}) is False
    assert D.quiet_s({}) == 600.0 and D.quiet_s({D.QUIET_ENV: "60"}) == 60.0 and D.quiet_s({D.QUIET_ENV: "x"}) == 600.0


@pytest.mark.parametrize("hour,out", [(8, True), (9, False), (12, False), (16, False), (17, True), (23, True), (0, True)])
def test_his_day_nine_to_five(hour, out):
    assert D.outside(HIS, hour) is out


def test_leaving_off_never_leaves_and_a_whole_day_never_leaves():
    assert not any(D.outside(dict(HIS, leaves=False), h) for h in range(24))
    assert not any(D.outside({"start": 0, "end": 0, "leaves": True}, h) for h in range(24))


def test_a_day_past_midnight():
    night = {"start": 22, "end": 6, "leaves": True}
    assert [h for h in range(24) if D.outside(night, h)] == list(range(6, 22))


def test_a_bad_day_record_means_she_stays():
    assert D.outside({"start": "x", "end": 17, "leaves": True}, 20) is False
    assert D.outside(None, 20) is False


def test_she_leaves_only_once_it_has_been_quiet():
    assert D.away(HIS, 17, quiet_for=599) is False                  # a talk at five o'clock finishes first
    assert D.away(HIS, 17, quiet_for=600) is True
    assert D.away(HIS, 12, quiet_for=9999) is False                 # never in her working day


def test_the_log_lines():
    assert D.line(("out", "walked out"), 17, HIS) == "the day's end: her room empty (walked out)"
    assert D.line(("back", "walk-in"), 9, HIS) == "the day starts: walk-in"
    assert D.line(("back", "walk-in"), 21, HIS) == "back after hours, someone spoke: walk-in"


# ---- the player's side --------------------------------------------------------------------------------------------
def _lift(names, ns):
    tree = ast.parse(COND)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes} == set(names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "house-conductor.py", "exec"), ns)  # noqa: S102
    return ns


def _ns(monkeypatch, day=HIS, hour=18, on_air="", heard=None):
    prefs = types.ModuleType("house_wall_prefs")
    prefs.work_day = lambda: dict(day)
    monkeypatch.setitem(sys.modules, "house_wall_prefs", prefs)
    asks = []

    def mic_busy(pause_s):
        asks.append(pause_s)
        return heard
    fake_time = types.SimpleNamespace(localtime=lambda t: types.SimpleNamespace(tm_hour=hour), time=time.time)
    return _lift({"_day_end_wants_out"}, {"crissa_day_end": D, "time": fake_time, "_render_on_air": lambda: on_air,
                                         "_mic_busy": mic_busy}), asks


def test_after_hours_and_quiet_she_goes(monkeypatch):
    ns, asks = _ns(monkeypatch, hour=18)
    st = {"active": 1000.0, "asked": 0.0}
    out, day, hour = ns["_day_end_wants_out"](st, 1000.0 + 601)
    assert out is True and hour == 18 and asks == [600.0]


def test_someone_spoke_after_hours_keeps_her(monkeypatch):
    ns, _ = _ns(monkeypatch, hour=18, heard="a turn 3 s ago")
    st = {"active": 1000.0, "asked": 0.0}
    out, _, _ = ns["_day_end_wants_out"](st, 1000.0 + 601)
    assert out is False and st["active"] == 1601.0


def test_on_the_air_keeps_her_and_the_ear_is_not_asked_in_working_hours(monkeypatch):
    ns, asks = _ns(monkeypatch, hour=18, on_air="a line is on the air")
    st = {"active": 0.0, "asked": 0.0}
    assert ns["_day_end_wants_out"](st, 5000.0)[0] is False and st["active"] == 5000.0
    ns, asks = _ns(monkeypatch, hour=12)
    assert ns["_day_end_wants_out"]({"active": 0.0, "asked": 0.0}, 5000.0)[0] is False and asks == []


def test_the_ear_is_asked_at_most_every_five_seconds(monkeypatch):
    ns, asks = _ns(monkeypatch, hour=18)
    st = {"active": 0.0, "asked": 0.0}
    for t in (1000.0, 1001.0, 1002.0, 1005.5):
        ns["_day_end_wants_out"](st, t)
    assert len(asks) == 2


def test_no_day_record_she_stays(monkeypatch):
    ns, _ = _ns(monkeypatch, hour=18)
    sys.modules["house_wall_prefs"].work_day = lambda: (_ for _ in ()).throw(OSError("no prefs"))
    assert ns["_day_end_wants_out"]({"active": 0.0, "asked": 0.0}, 9e9)[0] is False


def test_the_room_loop_reads_the_day_and_starts_for_it():
    loop = next(n for n in ast.parse(COND).body if isinstance(n, ast.FunctionDef) and n.name == "_phone_room_loop")
    src = ast.get_source_segment(COND, loop)
    assert "_day_end_wants_out(day_st" in src and "room.step(want_phone or want_day" in src
    assert "crissa_phone_room.on() or crissa_day_end.on()" in COND          # the loop runs for the day alone too
    assert '"active": time.time()' in src                                     # no walk-out at the player's start
