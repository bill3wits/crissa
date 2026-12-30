"""A LATE PLAYER IS NOT "NO DRAWN HEAD" (build 31, 12-27: the first line after a wake with a cold listening film went all tiles;
share FINDING-20261227-first-line-all-tiles-at-drill-start.md). Both readers of the player's /v1/mouth-tune (the bridge's
prepare_hold.drawn_head_on and house-speak's _ask_wall) read "no answer in 0.3 s" as "no drawn head". Now one shared reading
(lib/crissa_tune_last_good.py): THE PLAYER writes its three facts (on, answering, service) to a small file on a beat; a reader that
finds the player LATE (a time-out, the port listening) reads that file and, if it is under 30 s old, uses it. Mend 1 (S95).
CRISSA_TUNE_LAST_GOOD = 0 (old) | report (the row says what WOULD be used) | 1 (used). A stand-in player answers after 0.6 s."""
from __future__ import annotations

import importlib.util
import json
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


import sys  # noqa: E402

sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))
import crissa_tune_last_good as TL  # noqa: E402
from crissa_bridge import prepare_hold as PH  # noqa: E402

hs = _load("house_speak_tune_lg", "scripts/house-speak.py")

ON = {"flashhead": {"on": True, "answering": True, "service": "http://127.0.0.1:9"}, "sheet_lead_ms": 250.0}
OFF = {"flashhead": {"on": False, "answering": False}, "sheet_lead_ms": 250.0}
WARMING = {"flashhead": {"on": True, "answering": False}, "sheet_lead_ms": 250.0}
# what the player's own /v1/mouth-tune answer can carry on top (the moment's facts: NONE of these may stand in)
FULL = {"flashhead": {"on": True, "answering": True, "service": "http://127.0.0.1:9", "card_held": "a render page",
                      "loop": {"key": "v2-work-down", "frame": 37, "at": 1000.25, "fps": 24.0, "frames": 259}},
        "sheet_lead_ms": 250.0, "min_hold": 3}


class Player:
    """A stand-in player: /v1/mouth-tune answers `answer` after `delay` seconds."""

    def __init__(self, answer, delay):
        outer = self
        self.answer, self.delay, self.hits = answer, delay, 0

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                outer.hits += 1
                n = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(n)
                time.sleep(outer.delay)
                try:
                    body = json.dumps(outer.answer).encode()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionError):
                    pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def world(monkeypatch, tmp_path):
    for k in ("CRISSA_TUNE_LAST_GOOD", "CRISSA_TUNE_LAST_GOOD_MAX_AGE_S", "CRISSA_TUNE_WAIT_S", "CRISSA_TUNE_BEAT_S", "HOUSE_CONDUCTOR",
              "EAR_BRIDGE_PREPARE_HOLD", "EAR_BRIDGE_PREPARE_HOLD_TILES"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_TUNE_LAST_GOOD_FILE", str(tmp_path / "tune-last-good.json"))
    monkeypatch.setenv("EAR_BRIDGE_PREPARE_HOLD", "1")
    hs._WALL.clear()
    made = []

    def make(answer, delay):
        p = Player(answer, delay)
        made.append(p)
        return p
    yield types.SimpleNamespace(make=make, mp=monkeypatch, tmp=tmp_path)
    for p in made:
        p.stop()


def _rows():
    rows = []
    return rows, rows.append


# ---- the record is the player's: facts only, 0600, atomic -----------------------------------------------------------

def test_the_record_holds_three_facts_and_no_clock(world):
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "report")
    assert TL.write(FULL, now=1000.0)
    got, age = TL.load(now=1007.5)
    assert got == {"flashhead": {"on": True, "answering": True, "service": "http://127.0.0.1:9"}} and age == pytest.approx(7.5)
    raw = json.loads(Path(TL.store_path()).read_text())
    assert "loop" not in json.dumps(raw) and "card_held" not in json.dumps(raw) and "min_hold" not in json.dumps(raw)


def test_the_file_is_0600_and_nothing_is_written_at_mode_0(world):
    assert TL.write(ON) is False and not TL.store_path().exists()                    # mode 0 (unset)
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "report")
    assert TL.write(ON) and (TL.store_path().stat().st_mode & 0o777) == 0o600
    assert not [x for x in TL.store_path().parent.iterdir() if x.name.endswith(".tmp")]


def test_a_record_from_the_future_or_without_a_number_is_nothing(world):
    p = TL.store_path()
    p.write_text(json.dumps({"at": time.time() + 500, "answer": ON}))
    assert TL.load() == (None, None)
    p.write_text(json.dumps({"answer": ON}))
    assert TL.load() == (None, None)
    p.write_text("{torn")
    assert TL.load() == (None, None)


def test_the_readers_hold_nothing_in_memory(world):
    assert not hasattr(TL, "_MEM")
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "1")
    TL.write(ON)
    TL.store_path().unlink()                                                        # gone from the disk = gone for everyone
    assert PH.drawn_head_on(world.make(ON, 0.6).url) is False


def test_the_beat_writes_at_the_start_again_on_the_beat_and_clears_at_the_stop(world):
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "report")
    world.mp.setenv("CRISSA_TUNE_BEAT_S", "1")
    TL.write(OFF, now=1.0)                                                          # an earlier run's file
    state = {"a": WARMING}
    stop = threading.Event()
    th = threading.Thread(target=TL.beat_loop, args=(lambda: state["a"], stop), daemon=True)
    th.start()
    end = time.time() + 2
    while time.time() < end and not (TL.load()[0] or {}).get("flashhead", {}).get("on"):
        time.sleep(0.02)
    assert TL.load()[0]["flashhead"] == {"on": True, "answering": False}            # the old file was cleared, this run's written
    state["a"] = ON
    end = time.time() + 3
    while time.time() < end and not _drawn_now():
        time.sleep(0.05)
    assert _drawn_now() and TL.load()[1] < 2.0                                      # the change arrived within a beat
    stop.set()
    th.join(3)
    assert not TL.store_path().exists()                                             # cleared at the stop


def _drawn_now():
    return TL._drawn(TL.load()[0])


def test_what_a_write_costs(world):
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "report")
    t0 = time.perf_counter()
    for _ in range(200):
        TL.write(ON)
    per = (time.perf_counter() - t0) / 200
    print("one write: %.3f ms" % (per * 1000))
    assert per < 0.01                                                               # far under a 5 s beat: nothing to save by a slower one


def test_the_player_starts_the_beat_behind_the_switch_and_never_on_a_bench():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'if _tune_lg.mode() != "0" and not IS_BENCH:' in src and "target=_tune_lg.beat_loop" in src
    fn = src.split("def _tune_record_answer", 1)[1].split("\ndef ", 1)[0]
    assert "_flashhead_loop_clock" not in fn and ".frames(" not in fn and '"card_held"' not in fn and "knees_entry_draw" not in fn      # no film read, no clock


# ---- the readers against a slow stand-in player -------------------------------------------------------------------------

def test_default_is_the_old_behaviour_with_no_switch(world):
    assert TL.mode() == "0"
    assert TL.wait_s() == pytest.approx(0.3)
    assert TL.max_age_s() == 30.0


def test_switch_values_and_bounds(world):
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "report")
    assert TL.mode() == "report"
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "on")
    assert TL.mode() == "1"
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "nonsense")
    assert TL.mode() == "0"
    world.mp.setenv("CRISSA_TUNE_WAIT_S", "99")
    assert TL.wait_s() == 3.0
    world.mp.setenv("CRISSA_TUNE_WAIT_S", "0.01")
    assert TL.wait_s() == 0.1


def test_slow_answer_with_the_players_record_takes_the_prepared_road_at_1(world):
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "1")
    TL.write(ON)
    slow = world.make(ON, 0.6)
    rows, log = _rows()
    t0 = time.time()
    assert PH.drawn_head_on(slow.url, log=log) is True
    assert time.time() - t0 < 0.55
    r = [x for x in rows if x["event"] == "tune_last_good"][0]
    assert r["used"] is True and r["who"] == "prepare_hold" and r["why"].startswith("no answer")
    assert 0 <= r["age_s"] < 5 and r["answer_on"] is True
    assert PH.wanted(slow.url) is True


def test_at_report_the_row_says_what_would_be_used_and_nothing_changes(world):
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "report")
    TL.write(ON)
    rows, log = _rows()
    assert PH.drawn_head_on(world.make(ON, 0.6).url, log=log) is False
    r = [x for x in rows if x["event"] == "tune_last_good"][0]
    assert r["used"] is False and r["would_use"] is True


def test_at_0_the_old_behaviour_and_no_row_and_no_file(world):
    assert PH.drawn_head_on(world.make(ON, 0.0).url) is True
    rows, log = _rows()
    assert PH.drawn_head_on(world.make(ON, 0.6).url, log=log) is False
    assert rows == [] and not TL.store_path().exists()


def test_no_record_from_the_player_is_the_old_behaviour(world):
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "1")
    rows, log = _rows()
    assert PH.drawn_head_on(world.make(ON, 0.6).url, log=log) is False
    assert "no record from the player" in rows[0]["why"]


def test_a_real_off_answer_is_no_drawn_head_at_once_and_removes_the_file(world):
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "1")
    TL.write(ON)
    assert PH.drawn_head_on(world.make(OFF, 0.0).url) is False
    assert not TL.store_path().exists()
    assert PH.drawn_head_on(world.make(ON, 0.6).url) is False


def test_a_real_off_beats_a_holder_in_another_process(world):
    """house-speak reads off and removes the file; the bridge (another process) has no copy to lean on."""
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "1")
    TL.write(ON)
    world.mp.setenv("HOUSE_CONDUCTOR", world.make(OFF, 0.0).url)
    hs._WALL.clear()
    assert hs._ask_wall()["flashhead"]["on"] is False
    assert PH.drawn_head_on(world.make(ON, 0.6).url) is False


def test_the_bound_is_seconds_not_minutes(world):
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "1")
    rows, log = _rows()
    TL.write(ON, now=time.time() - 31)
    assert PH.drawn_head_on(world.make(ON, 0.6).url, log=log) is False
    assert "older than 30 s" in rows[0]["why"]
    TL.write(ON, now=time.time() - 29)
    assert PH.drawn_head_on(world.make(ON, 0.6).url) is True


def test_a_record_that_says_warming_never_means_a_drawn_head(world):
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "1")
    TL.write(WARMING)
    assert PH.drawn_head_on(world.make(ON, 0.6).url) is False


def test_a_player_that_is_down_is_not_late_no_stand_in_and_the_old_road_at_once(world):
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "1")
    TL.write(ON)
    rows, log = _rows()
    t0 = time.time()
    assert PH.drawn_head_on("http://127.0.0.1:9", log=log) is False
    assert time.time() - t0 < 0.25
    assert rows[0]["used"] is False and rows[0]["would_use"] is False and "not listening" in rows[0]["why"]
    world.mp.setenv("HOUSE_CONDUCTOR", "http://127.0.0.1:9")
    hs._WALL.clear()
    with pytest.raises(Exception):
        hs._ask_wall()
    assert hs._LINE["tune_last_good"]["used"] is False


def test_the_wait_is_a_setting(world):
    world.mp.setenv("CRISSA_TUNE_WAIT_S", "1.0")
    assert PH.drawn_head_on(world.make(ON, 0.6).url) is True
    world.mp.setenv("CRISSA_TUNE_WAIT_S", "0.3")
    assert PH.drawn_head_on(world.make(ON, 0.6).url) is False


def test_house_speak_asks_the_same_way_and_agrees_with_the_bridge(world):
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "1")
    TL.write(ON)
    slow = world.make(ON, 0.6)
    world.mp.setenv("HOUSE_CONDUCTOR", slow.url)
    d = hs._ask_wall()
    assert d["flashhead"]["on"] is True and PH.drawn_head_on(slow.url) is True
    ms, why = hs.resolve_flashhead_lead_ms(wall=d)
    assert ms > 0 and "on and its service answers" in why
    assert hs._LINE.get("tune_last_good", {}).get("used") is True


def test_house_speak_at_report_and_0_raises_as_before(world):
    for v in ("report", "0"):
        world.mp.setenv("CRISSA_TUNE_LAST_GOOD", v)
        TL.write(ON)
        hs._WALL.clear()
        world.mp.setenv("HOUSE_CONDUCTOR", world.make(ON, 0.6).url)
        with pytest.raises(Exception):
            hs._ask_wall()


def test_house_speak_without_any_answer_gives_the_old_fallback_lead(world):
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "1")
    world.mp.setenv("HOUSE_CONDUCTOR", world.make(ON, 0.6).url)
    ms, why = hs.resolve_sheet_lead_ms()
    assert ms == hs.LEAD_FALLBACK_MS and "did not answer" in why


# ---- THE STAND-IN CARRIES NO CLOCK ---------------------------------------------------------------------------------------

def test_a_stand_in_leads_to_a_prepared_line_with_no_stale_start_picture(world):
    """Even if a foreign or older record holds her old film and frame, the stand-in has none: the prepared line is sent with no
    loop_clock, so the drawing service starts it as it starts any line the player names no clock for (its default start picture,
    flashhead-service._loop_start returns at once; the player's takeover rule judges the pictures)."""
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "1")
    world.mp.setenv("HOUSE_SPEAK_FLASHHEAD_READY", "1")
    TL.store_path().write_text(json.dumps({"at": time.time(), "answer": FULL}))      # a record that does carry a clock
    world.mp.setenv("HOUSE_CONDUCTOR", world.make(FULL, 0.6).url)
    world.mp.delenv("HOUSE_FLASHHEAD_URL", raising=False)
    world.mp.setattr(hs, "_FLASHHEAD", {})
    world.mp.setattr(hs, "_LINE", {})
    hs._WALL.clear()
    d = hs._ask_wall()
    assert "loop" not in d["flashhead"] and "card_held" not in d["flashhead"] and "sheet_lead_ms" not in d
    assert hs.loop_start_fields() == {} and "loop_key" not in hs._LINE
    hs.prime_flashhead_lead()
    prep = hs._prepared_for(24000)
    assert prep is not None and prep.extra == {} and prep.url == "http://127.0.0.1:9"


# ---- THE IMPORTS ARE GUARDED ------------------------------------------------------------------------------------------------

def test_a_missing_module_never_stops_a_line_in_house_speak(world):
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "1")
    world.mp.setitem(sys.modules, "crissa_tune_last_good", None)                     # the import now raises ImportError
    hs._WALL.clear()
    world.mp.setenv("HOUSE_CONDUCTOR", world.make(ON, 0.0).url)
    assert hs._ask_wall()["flashhead"]["on"] is True                                 # the old ask
    hs._WALL.clear()
    world.mp.setenv("HOUSE_CONDUCTOR", world.make(ON, 0.6).url)
    with pytest.raises(Exception):
        hs._ask_wall()                                                               # the old road, not an ImportError
    assert not isinstance(sys.exc_info()[1], ImportError)


def test_a_missing_module_never_stops_the_bridge_and_a_broken_one_costs_no_answer(world):
    world.mp.setitem(sys.modules, "crissa_tune_last_good", None)
    world.mp.setitem(sys.modules, "crissa_procgroup", types.SimpleNamespace(stop_now=lambda p: None))
    spec = importlib.util.spec_from_file_location("prepare_hold_blind", ROOT / "modules/ear/crissa_bridge/prepare_hold.py")
    blind = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(blind)
    assert blind._TL is None
    assert blind.drawn_head_on(world.make(ON, 0.0).url) is True
    assert blind.drawn_head_on(world.make(ON, 0.6).url) is False
    # a shared reading that itself breaks: the answer it already fetched is still used
    world.mp.setattr(TL, "read", lambda fetch, **k: (fetch(0.3), 1 / 0)[1])
    assert PH.drawn_head_on(world.make(ON, 0.0).url) is True


# ---- THE STALE "ON": the head went off a few seconds ago and the record still says on --------------------------------------

def test_stale_on_ends_safely_a_refused_prepared_line_plays_by_the_cap(world):
    world.mp.setenv("CRISSA_TUNE_LAST_GOOD", "1")
    world.mp.setenv("HOUSE_SPEAK_FLASHHEAD_READY", "1")
    TL.write(ON)
    world.mp.setenv("HOUSE_CONDUCTOR", world.make(ON, 0.6).url)
    world.mp.delenv("HOUSE_FLASHHEAD_URL", raising=False)
    world.mp.setattr(hs, "_FLASHHEAD", {})
    world.mp.setattr(hs, "_LINE", {})
    world.mp.setattr(hs, "LEAD_SILENCE_MS", 400)
    hs._WALL.clear()
    hs._ask_wall()
    assert hs.prime_flashhead_lead() == 0.0 and hs._FLASHHEAD.get("ready") is True

    def dead_post(path, body, *a):
        raise ConnectionRefusedError("the drawing service is gone")
    prep = hs._Prepared(24000, "http://127.0.0.1:9", post=dead_post, get=lambda p: {})
    prep.add(b"\x00\x01" * 24000)
    end = time.time() + 2
    while not prep.refused and time.time() < end:
        time.sleep(0.01)
    assert prep.refused
    t = {"now": 0.0}
    waited = hs._wait_drawn(prep, cap_s=3.0, clock=lambda: t["now"], sleep=lambda dt: t.__setitem__("now", t["now"] + dt), busy=lambda: 0)
    assert waited <= 3.1 and hs._LINE["drawn_wait_why"].startswith(("cap", "refused"))


def test_stale_on_with_a_service_that_never_draws_waits_only_to_the_cap(world):
    world.mp.setenv("HOUSE_SPEAK_FLASHHEAD_READY", "1")
    world.mp.setattr(hs, "_LINE", {})
    prep = types.SimpleNamespace(refused="", retry=lambda: False, shown_s=lambda: 0.0)
    t = {"now": 0.0}
    waited = hs._wait_drawn(prep, cap_s=3.0, clock=lambda: t["now"], sleep=lambda dt: t.__setitem__("now", t["now"] + dt), busy=lambda: 0)
    assert 2.9 <= waited <= 3.1 and hs._LINE["drawn_wait_why"] == "cap"


# ---- the shipped values and the vendor map -----------------------------------------------------------------------------

def test_shipped_values_and_the_vendor_pair():
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())["env"]
    assert d["CRISSA_TUNE_LAST_GOOD"] == "report" and d["CRISSA_TUNE_LAST_GOOD_MAX_AGE_S"] == "30"
    pk = json.loads((ROOT / "config" / "crissa-packages.json").read_text())["packages"]
    assert pk["crissa-ear"]["vendor"]["lib/crissa_tune_last_good.py"] == "modules/ear/crissa_bridge/crissa_tune_last_good.py"
