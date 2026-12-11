"""(b28) The drawn head waits for card room instead of exiting and restarting every 2 s. Stand-in card reader, no GPU."""
from __future__ import annotations

import importlib.util
import json
import os
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "flashhead_service_wr", os.environ.get("FH_SERVICE_PATH") or (ROOT / "scripts" / "flashhead-service.py"))
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)
GiB = 1024 ** 3
CCFG = {"vram_cap_gb": 11.0, "headroom_gb": 1.0}


def test_switch_defaults_on_and_zero_turns_it_off():
    assert S.wait_for_room_on({}) is True
    for off in ("0", "false", "off", "no"):
        assert S.wait_for_room_on({"HOUSE_FLASHHEAD_WAIT_FOR_ROOM": off}) is False


def test_waits_looks_every_interval_and_loads_when_room_appears():
    free = [6.75 * GiB, 6.75 * GiB, 9 * GiB, 13 * GiB]
    sleeps, seen = [], []
    status = {}
    ok, why = S.wait_for_room(lambda: S.room(int(free.pop(0)), 0, CCFG), status, sleep=sleeps.append,
                              on_look=lambda ok, why, n: seen.append((ok, n, status["why"])))
    assert ok is True and sleeps == [S.ROOM_LOOK_S] * 3 and S.ROOM_LOOK_S == 15.0
    assert [o for o, _n, _w in seen] == [False, False, False, True]
    assert seen[0][2].startswith("waiting for card memory: only 6.75 GiB") and status["why"] == ""


def test_a_card_that_never_frees_keeps_waiting_up_to_the_test_bound():
    status = {}
    ok, _why = S.wait_for_room(lambda: S.room(5 * GiB, 0, CCFG), status, sleep=lambda s: None, max_looks=4)
    assert ok is False and status["looks"] == 4 and "waiting for card memory" in status["why"]


def test_waiting_page_health_says_not_ready_and_why():
    status = {"why": "waiting for card memory: only 6.75 GiB free", "looks": 2}
    srv = S.start_waiting_page("127.0.0.1", 0, status)
    try:
        port = srv.server_address[1]
        h = json.loads(urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=5).read())
        assert h["ok"] is True and h["ready"] is False and h["why"].startswith("waiting for card memory")
        assert h["waiting_for_room"] is True
        status["why"] = "changed"
        h2 = json.loads(urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=5).read())
        assert h2["why"] == "changed"
    finally:
        srv.shutdown()
        srv.server_close()


def test_main_uses_the_wait_unless_switched_off():
    src = (ROOT / "scripts" / "flashhead-service.py").read_text(encoding="utf-8")
    i = src.index('say("card_room", note=why)\n    if not ok and wait_for_room_on()')
    assert "start_waiting_page" in src[i:i + 900] and "wait_for_room(" in src[i:i + 900]
