"""b30 12-18: the short greeting after a wake waits for her walk-in, ON ENTRY ONLY (his 07:1x: 'that worked well but for an
early hey ... entry is mover so it does not render there', 'put it after ... so the flashhead gets its start', '*only on
entry* not everywhere or latency will soar'). EAR_BRIDGE_ACK_AFTER_ENTRY 1 (default) | report | 0. Invented states only."""
from __future__ import annotations

import ast
import os
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "lib",):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import crissa_day_end as D  # noqa: E402

BRIDGE = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
DAY = {"start": 9, "end": 17, "leaves": True}


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    for k in ("EAR_BRIDGE_ACK_AFTER_ENTRY", "CRISSA_DAY_END_WAKE_WAIT_S"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    D._READ.clear()


def _ns(rows):
    want = {"ack_after_entry_mode", "_ack_after_entry"}
    nodes = [n for n in ast.parse(BRIDGE).body if isinstance(n, ast.FunctionDef) and n.name in want]
    assert len(nodes) == 2
    ns = {"os": os, "time": time, "_log": rows.append}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "ear_bridge.py", "exec"), ns)  # noqa: S102
    return ns


def test_the_switch():
    ns = _ns([])
    m = ns["ack_after_entry_mode"]
    assert m({}) == "on" and m({"EAR_BRIDGE_ACK_AFTER_ENTRY": "0"}) == "off"
    assert m({"EAR_BRIDGE_ACK_AFTER_ENTRY": "report"}) == "report"


def test_in_the_room_nothing_waits_and_nothing_is_logged():
    rows = []
    t0 = time.time()
    _ns(rows)["_ack_after_entry"]({"session_id": "s1"})
    assert time.time() - t0 < 0.3 and rows == []


def test_on_entry_it_waits_until_she_is_in():
    rows = []
    D.write_state(True, why="day", walking="in", day=DAY)

    def walk_in_ends():
        time.sleep(0.5)
        D.write_state(False, day=DAY)
    threading.Thread(target=walk_in_ends, daemon=True).start()
    t0 = time.time()
    _ns(rows)["_ack_after_entry"]({"session_id": "s2"})
    took = time.time() - t0
    assert 0.4 < took < 2.0
    assert rows[0]["event"] == "ack_after_entry" and rows[0]["state"] == "waited" and rows[0]["here"] is True
    assert rows[0]["walking"] == "in" and rows[0]["session_id"] == "s2"


def test_the_wait_is_capped(monkeypatch):
    monkeypatch.setenv("CRISSA_DAY_END_WAKE_WAIT_S", "0.4")
    rows = []
    D.write_state(True, why="day", day=DAY)
    t0 = time.time()
    _ns(rows)["_ack_after_entry"]({})
    assert 0.3 < time.time() - t0 < 1.5 and rows[0]["here"] is False


def test_a_phone_call_is_not_an_entry():
    rows = []
    D.write_state(True, why="phone", day=DAY)
    t0 = time.time()
    _ns(rows)["_ack_after_entry"]({})
    assert time.time() - t0 < 0.3 and rows == []


def test_report_says_it_would_and_off_does_nothing(monkeypatch):
    D.write_state(True, why="day", day=DAY)
    rows = []
    monkeypatch.setenv("EAR_BRIDGE_ACK_AFTER_ENTRY", "report")
    t0 = time.time()
    _ns(rows)["_ack_after_entry"]({})
    assert time.time() - t0 < 0.3 and rows[0]["state"] == "would_wait"
    rows.clear()
    monkeypatch.setenv("EAR_BRIDGE_ACK_AFTER_ENTRY", "0")
    _ns(rows)["_ack_after_entry"]({})
    assert rows == []


def test_the_greeting_waits_first_and_only_the_greeting():
    body = BRIDGE.split("def bare_wake_ack(", 1)[1].split("\ndef ", 1)[0]
    assert body.index("_ack_after_entry(meta)") < body.index("_target_from_meta(meta)")
    assert BRIDGE.count("_ack_after_entry(meta)") == 1          # nowhere else: answers keep their speed
