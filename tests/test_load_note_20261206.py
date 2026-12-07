"""b26 (cb's F2 finding 12-06): the drawing service publishes the load the moment its median turns slow (HOUSE_FLASHHEAD_LOAD_NOTE, default off),
so the bridge's _wanted sees `loaded` at the take and re-cuts the armed piece. Two writers, two files; the reverse expires by itself."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))
from test_pause_trigger_20261206 import _hub  # noqa: E402,F401
from crissa_bridge import ear_bridge as eb  # noqa: E402

_spec = importlib.util.spec_from_file_location("flashhead_service_ln", ROOT / "scripts" / "flashhead-service.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)

S1 = "And God said, Let there be light: and there was light, and it was good beyond all the telling of it."
S2 = "He divided the waters from the waters, and called the firmament Heaven, and the evening and the morning were the second day."
BIG = " ".join([S1, S2, S1, S2, S1, S2])


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(eb, "HOME", tmp_path)
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SENTENCE_ENDS", "1")
    f = tmp_path / "logs" / "relief-valve-load-svc.json"
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOAD_NOTE_FILE", str(f))
    return f


def _hub_note(monkeypatch):
    import test_pause_trigger_20261206 as T
    T.S = S
    return T._hub(monkeypatch, valve_trigger=True)


def test_off_by_default_nothing_is_written(home, monkeypatch):
    monkeypatch.delenv("HOUSE_FLASHHEAD_LOAD_NOTE", raising=False)
    hub = _hub_note(monkeypatch)
    hub._load_note(True)
    assert not home.exists()


def test_slow_writes_loaded_with_the_stand_rule_and_quiet_writes_false(home, monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOAD_NOTE", "1")
    hub = _hub_note(monkeypatch)
    hub._load_note(True)
    rec = json.loads(home.read_text())
    assert rec["loaded"] is True and 19.0 < rec["until"] - rec["t"] <= 20.0 and rec["src"] == "service"
    t0 = rec["t"]
    hub._load_note(True)                                      # refreshed at most every 5 s
    assert json.loads(home.read_text())["t"] == t0
    hub._load_note(False)
    rec = json.loads(home.read_text())
    assert rec["loaded"] is False and rec["until"] == rec["t"]


def test_the_bridge_recuts_an_armed_piece_when_only_the_service_knows(home, monkeypatch):
    import time
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOAD_NOTE", "1")
    logged = []
    monkeypatch.setattr(eb, "_log", lambda d: logged.append(d))
    hub = _hub_note(monkeypatch)
    r = eb.StreamReader.__new__(eb.StreamReader)
    r.chunk = r.first = 760
    r.pieces = []
    r._want = {0: BIG}
    r._done = True
    assert r._wanted(BIG + " tail.", 0) == (BIG, len(BIG))      # no note anywhere: the armed piece is said as armed (quiet)
    r._want = {0: BIG}
    hub._load_note(True)                                         # the service's median turns slow during the piece before
    assert r._wanted(BIG + " tail.", 0) is None and 0 not in r._want
    assert [d["event"] for d in logged] == ["reading_recut"]


def test_the_load_going_away_expires_the_note(home, monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOAD_NOTE", "1")
    hub = _hub_note(monkeypatch)
    hub._load_note(True)
    t = json.loads(home.read_text())["t"]
    assert eb._load_chunk(760, now=t + 5) == 200 and eb._load_chunk(760, now=t + 21) == 760   # stands 20 s, then today's size
    hub._load_note(False)
    assert eb._load_chunk(760, now=t + 6) == 760


def test_explicit_path_reads_only_that_file(home, monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOAD_NOTE", "1")
    hub = _hub_note(monkeypatch)
    hub._load_note(True)
    assert eb._load_chunk(760, path=tmp_path / "none.json") == 760


def test_service_and_bridge_find_one_file_from_one_state_home(tmp_path):
    """cb's check (2): in a kit the service writes and the bridge reads the SAME state home (crissa_home.HOME via CRISSA_HOME), with no path env."""
    import subprocess
    code = r'''
import importlib.util, json, os, sys
root = sys.argv[1]
sys.path[:0] = [root + "/lib", root + "/tests", root + "/modules/ear"]
from crissa_bridge import ear_bridge as eb
import test_pause_trigger_20261206 as T
spec = importlib.util.spec_from_file_location("fs", root + "/scripts/flashhead-service.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
T.S = S
hub = T._hub(__import__("pytest").MonkeyPatch(), valve_trigger=True)
hub._load_note(True)
print(json.dumps({"home": str(eb.HOME), "chunk": eb._load_chunk(760)}))
'''
    env = {k: v for k, v in __import__("os").environ.items() if k not in ("HOUSE_FLASHHEAD_LOAD_NOTE_FILE",)}
    env.update(CRISSA_HOME=str(tmp_path), HOUSE_FLASHHEAD_LOAD_NOTE="1", HOUSE_RELIEF_VALVE_SHARE="0.40", HOUSE_RELIEF_VALVE_SENTENCE_ENDS="1")
    out = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT)], env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-600:]
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["home"] == str(tmp_path) and got["chunk"] == 200
    assert (tmp_path / "logs" / "relief-valve-load-svc.json").exists()


def test_a_one_tick_blip_costs_one_recut_and_the_flip_back_restores_at_once(home, monkeypatch):
    """cb's check (1): slow True for one tick (rho_med 1.052 on Power Saver, quiet 0.93) then False. The note says loaded for those ticks and
    loaded:false at the flip back, so the next take is 760 again; at most the armed piece taken inside that second is re-cut once."""
    import time
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOAD_NOTE", "1")
    hub = _hub_note(monkeypatch)
    hub._load_note(True)
    t = json.loads(home.read_text())["t"]
    assert eb._load_chunk(760, now=t + 0.5) == 200
    hub._load_note(False)
    assert eb._load_chunk(760, now=t + 0.9) == 760
