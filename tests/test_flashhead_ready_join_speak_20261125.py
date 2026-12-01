"""(a2) her sound starts when the drawn head is ready and (b) the rest of a reply joins the running drawing: house-speak's side
(scripts/house-speak.py, 2026-11-25, G2). No sound, no card: house-speak's own pieces against the service's real Hub (its
methods called in place of HTTP) with a fake drawer. Pinned: both off = today (the fixed lead); READY drops the fixed lead and
waits for the first SHOWN chunk (cap, a refused line offered once more); the voice's end tells the service the length; JOIN
asks the service, plays at the joined time (pad cut to fit), abandons a join it cannot keep or that is stopped."""
from __future__ import annotations

import base64
import json
import importlib.util
import time
import types
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


hs = _load("house_speak_ready_join", "scripts/house-speak.py")
S = _load("flashhead_service_ready_join", "scripts/flashhead-service.py")
SR = 24000
SPEAK = (ROOT / "scripts" / "house-speak.py").read_text()
BODY = SPEAK.split("def voice_stream_play(", 1)[1].split("\ndef ", 1)[0]
ON = {"flashhead": {"on": True, "answering": True, "service": "http://svc"}}


class Clock:
    def __init__(self, t=0.0):
        self.t = t

    def __call__(self):
        return self.t


class Draw:
    def __init__(self):
        self.resets = 0

    def reset(self, anchor=None):
        self.resets += 1

    def draw(self, samples, sr):
        return [np.full((8, 8, 3), 60, np.uint8) for _ in range(28)]


def _wire(hub):
    """house-speak's post / get, answered by the Hub in this process (BadRequest -> an exception, as HTTP 400 is)."""
    routes = {"/line/feed": hub.feed, "/line/end": hub.end, "/line/schedule": hub.schedule, "/line/cancel": hub.cancel,
              "/line/join": hub.join, "/line/unjoin": hub.unjoin}

    def post(path, body, *timeout):
        return routes[path](body)

    def get(path):
        return hub.line_state(path.split("line=", 1)[1])
    return post, get


def _settle(cond, s=2.0):
    end = time.time() + s
    while not cond() and time.time() < end:
        time.sleep(0.01)
    return cond()


def _pcm(seconds, value=900):
    return np.full(int(round(seconds * SR)), value, "<i2").tobytes()


@pytest.fixture
def fresh(monkeypatch):
    monkeypatch.setattr(hs, "_FLASHHEAD", {})
    monkeypatch.setattr(hs, "_JOIN", {"j": None})
    monkeypatch.setattr(hs, "_LINE", {})
    monkeypatch.setattr(hs, "LEAD_SILENCE_MS", 400)
    monkeypatch.setattr(hs, "_WALL", {"d": ON})
    for k in ("HOUSE_SPEAK_FLASHHEAD_READY", "HOUSE_SPEAK_FLASHHEAD_JOIN", "HOUSE_FLASHHEAD_URL"):
        monkeypatch.delenv(k, raising=False)
    return monkeypatch


# ---- the switches ---------------------------------------------------------------------------------------------------------

def test_off_is_the_fixed_lead_as_today(fresh):
    assert hs.prime_flashhead_lead() == 1300.0 and hs.LEAD_SILENCE_MS == 1700 and not hs._FLASHHEAD.get("ready")
    assert hs.flashhead_join_on({}) is False and hs.flashhead_ready_on({}) is False


def test_ready_drops_the_fixed_lead_and_keeps_her_sound_going_to_the_drawn_head(fresh):
    fresh.setenv("HOUSE_SPEAK_FLASHHEAD_READY", "1")
    assert hs.prime_flashhead_lead() == 0.0 and hs.LEAD_SILENCE_MS == 400
    assert hs._FLASHHEAD["ready"] is True and hs.flashhead_lead_ms() == 0.0 and hs.flashhead_early_on({}) is True
    assert hs._prepared_for(SR) is not None                 # every line is prepared, held or not


def test_ready_with_the_drawn_head_off_is_nothing(fresh):
    fresh.setenv("HOUSE_SPEAK_FLASHHEAD_READY", "1")
    fresh.setattr(hs, "_WALL", {"d": {"flashhead": {"on": False}}})
    assert hs.prime_flashhead_lead() == 0.0 and not hs._FLASHHEAD.get("ready") and hs._prepared_for(SR) is None


# ---- (a2) the wait for the first pictures -------------------------------------------------------------------------------

def test_the_wait_ends_when_the_first_shown_chunk_is_drawn(fresh):
    hub = S.Hub(25.0, 28, 448, None, dict(S.DEFAULTS, quiet_lead_chunks=1), clock=Clock(10.0))
    post, get = _wire(hub)
    prep = hs._Prepared(SR, "http://svc", post=post, get=get)
    prep.add(_pcm(2.0))
    assert _settle(lambda: hub.sound is not None and hub.sound.have_s() >= 3.1)
    t = {"now": 0.0}
    d = Draw()

    def sleep(dt):                                          # each poll lets the drawer draw one chunk
        t["now"] += dt
        S.work_once(hub, d, 80)
    waited = hs._wait_drawn(prep, cap_s=3.0, clock=lambda: t["now"], sleep=sleep)
    assert hub.line_state(prep.line)["shown_drawn_s"] == 1.12 and hub.next_ci == 2      # the quiet lead + one shown chunk
    assert waited == pytest.approx(0.08) and hs._LINE["drawn_wait_why"] == "drawn"


def test_the_wait_never_passes_the_cap(fresh):
    prep = types.SimpleNamespace(refused="", retry=lambda: False, shown_s=lambda: 0.0)
    t = {"now": 0.0}
    waited = hs._wait_drawn(prep, cap_s=0.5, clock=lambda: t["now"], sleep=lambda dt: t.__setitem__("now", t["now"] + dt))
    assert waited == pytest.approx(0.52, abs=0.05) and hs._LINE["drawn_wait_why"] == "cap"


def test_a_refused_line_is_offered_again_once_under_a_new_name(fresh):
    posts = []
    fail = {"on": True}

    def post(path, body):
        posts.append((path, body["line"]))
        if fail["on"]:
            raise OSError("busy")
        return {}
    prep = hs._Prepared(SR, "http://svc", post=post, get=lambda p: {"in_hand": True, "shown_drawn_s": 0.0})
    prep.add(_pcm(1.5))
    assert _settle(lambda: prep.refused)
    first = prep.line
    fail["on"] = False
    assert prep.retry() is True and prep.line == first + "-r" and prep.retry() is False
    assert _settle(lambda: sum(1 for _, ln in posts if ln == first + "-r") == 2)        # both rows again


def test_the_voices_end_tells_the_service_the_length_after_the_rows(fresh):
    posts = []
    prep = hs._Prepared(SR, "http://svc", post=lambda path, body: posts.append((path, body)), get=lambda p: {})
    prep.add(_pcm(1.5))
    prep.end()
    assert _settle(lambda: len(posts) == 3)
    assert posts[-1] == ("/line/end", {"line": prep.line, "sound_s": 1.5}) and posts[0][0] == "/line/feed"


def test_the_stream_path_waits_for_the_pictures_under_the_speech_lock_then_pads_as_usual():
    lock = BODY.index("speech_cm.__enter__()")
    wait = BODY.index("_wait_drawn(prep)")
    pad = BODY.index("player.stdin.write(pad)")
    assert lock < wait < pad
    assert "resp = _ReadAhead(resp, read_bytes, prep.add, on_eof=(prep.end if ready else None))" in BODY


# ---- (b) the rest of a reply joins ------------------------------------------------------------------------------------------

def _on_air_hub(clock):
    hub = S.Hub(25.0, 28, 448, None, dict(S.DEFAULTS, join_lines=True), clock=clock)
    hub.feed({"line": "L", "t0": 100.0, "sr": SR, "rows": [[100.0, base64.b64encode(_pcm(2.0)).decode()]]})
    hub.end({"line": "L", "sound_s": 2.0})
    while S.work_once(hub, Draw(), 80):                     # her clause drawn as far as it goes (the part chunk waits)
        pass
    return hub


def test_join_is_off_unless_switched_and_never_for_a_held_line(fresh):
    fresh.setattr(hs, "_FLASHHEAD", {"ready": True})
    assert hs._join_for(SR, _pcm(0.5)) is None              # HOUSE_SPEAK_FLASHHEAD_JOIN unset
    fresh.setenv("HOUSE_SPEAK_FLASHHEAD_JOIN", "1")
    fresh.setattr(hs, "_HOLD", {"on": True, "released": types.SimpleNamespace(is_set=lambda: False)})
    assert hs._join_for(SR, _pcm(0.5)) is None              # a held first line is prepared, never joined


def test_the_rest_is_placed_and_played_at_the_joined_time(fresh):
    clock = Clock(100.3)
    hub = _on_air_hub(clock)
    post, _ = _wire(hub)
    j = hs._Join(SR, "http://svc", 0.4, post=post)
    assert j.ask(_pcm(0.6)) is True and j.t == pytest.approx(102.4)
    j.add(_pcm(1.4))
    j.end()
    assert _settle(lambda: hub.sound.ended and hub.sound.wall_end() == pytest.approx(104.4))
    # under the speech lock at 102.1: the pad is cut so her first sample is heard at the joined time (+ the sheet lead)
    assert hs._join_pad_s(j, 102.1, 0.05, 0.09) == pytest.approx(102.4 + 0.05 - 102.1 - 0.09)
    assert hs._join_pad_s(j, 102.42, 0.05, 0.09) is None   # too late: abandoned, played as its own line


def test_a_refused_join_leaves_the_line_alone(fresh):
    clock = Clock(100.3)
    hub = S.Hub(25.0, 28, 448, None, dict(S.DEFAULTS, join_lines=True), clock=clock)
    post, _ = _wire(hub)
    j = hs._Join(SR, "http://svc", 0.4, post=post)
    assert j.ask(_pcm(0.6)) is False and "no line in hand" in j.why and j.t is None


def test_abandon_ends_the_drawing_at_the_join_and_a_stop_before_play_abandons(fresh):
    clock = Clock(100.3)
    hub = _on_air_hub(clock)
    post, _ = _wire(hub)
    j = hs._Join(SR, "http://svc", 0.4, post=post)
    assert j.ask(_pcm(1.0))
    fresh.setattr(hs, "_JOIN", {"j": j})
    fresh.setattr(hs, "_HOLD", {"on": False, "released": types.SimpleNamespace(is_set=lambda: True), "prep": None})
    for name in ("_page_line_stop", "_mouth_air", "_mouth_cut", "_line_end"):
        fresh.setattr(hs, name, lambda *a, **k: None)

    class Exit(Exception):
        pass

    def _exit(code):
        raise Exit()
    fresh.setattr(hs.os, "_exit", _exit)
    with pytest.raises(Exit):
        hs._air_sigterm(15, None)
    assert j.dead and not hub.sound.joins and hub.sound.wall_end() == pytest.approx(102.4)


def test_the_stream_path_plays_a_joined_rest_at_its_time():
    assert "join = _join_for(sr, bytes(buf)) if (ready and exact and not (slow or force_buf)) else None" in BODY
    assert "jp = _join_pad_s(join, t_pad, sheet_lead_s(), MOUTH_LATENCY_MS / 1000.0)" in BODY
    assert BODY.index("lead_s = jp") < BODY.index("player.stdin.write(pad)")
    assert BODY.index("join.abandon()") < BODY.index("player.stdin.write(pad)")


def test_with_ready_on_a_cut_reaches_the_drawn_head_even_on_the_house(fresh):
    posts = []
    fresh.setattr(hs, "_HOUSE", True)                       # the cut sheet is off on the house
    fresh.setattr(hs, "MOUTH_URL", "http://bench/v1/mouth")
    fresh.setattr(hs, "_LIVE_AIR", {"air": types.SimpleNamespace(air_at=100.0)})
    fresh.setattr(hs.urllib.request, "urlopen", lambda req, timeout=0: posts.append(req.data) or types.SimpleNamespace(close=lambda: None))
    hs._mouth_cut()
    assert posts == []                                      # off: today on the house, nothing posted
    fresh.setattr(hs, "_FLASHHEAD", {"ready": True})
    hs._mouth_cut()
    assert len(posts) == 1 and b'"cut": true' in posts[0]


def test_the_wait_ends_at_once_when_the_service_declines_the_line(fresh):
    prep = hs._Prepared(SR, "http://svc", post=lambda path, body: {}, get=lambda p: {"in_hand": True, "shown_drawn_s": 0.0,
                                                                                    "declined": "running slow"})
    t = {"now": 0.0}
    waited = hs._wait_drawn(prep, cap_s=3.0, clock=lambda: t["now"], sleep=lambda dt: t.__setitem__("now", t["now"] + dt))
    assert waited == 0.0 and hs._LINE["drawn_wait_why"].startswith("declined")


def test_her_brain_busy_at_the_start_waits_for_two_chunks_off_by_default(fresh):
    assert hs.brain_busy({}) == 0                                            # no page named: off
    env = {"HOUSE_SPEAK_FLASHHEAD_BUSY_URL": "http://b/v1/loads"}
    assert hs.brain_busy(env, get=lambda u: {"loads": [{"num_running_reqs": 1}]}) == 0       # her own reply only
    assert hs.brain_busy(env, get=lambda u: {"loads": [{"num_running_reqs": 2, "num_waiting_reqs": 1}]}) == 3
    assert hs.brain_busy(env, get=lambda u: (_ for _ in ()).throw(OSError("down"))) == 0
    shown = {"s": 0.0}
    prep = types.SimpleNamespace(refused="", retry=lambda: False, shown_s=lambda: shown["s"])
    t = {"now": 0.0}

    def sleep(dt):
        t["now"] += dt
        shown["s"] = min(2.24, shown["s"] + 0.04)
    hs._wait_drawn(prep, cap_s=5.0, clock=lambda: t["now"], sleep=sleep, busy=lambda: 0)
    assert shown["s"] == pytest.approx(1.12, abs=0.05)                      # one chunk, as before
    shown["s"], t["now"] = 0.0, 0.0
    hs._wait_drawn(prep, cap_s=5.0, clock=lambda: t["now"], sleep=sleep, busy=lambda: 2)
    assert shown["s"] == pytest.approx(2.24, abs=0.05) and hs._LINE["brain_busy_reqs"] == 2


def test_a_warm_house_speak_waits_for_its_arguments_then_runs_as_if_started_now(monkeypatch):
    import io
    monkeypatch.setattr(hs.sys, "argv", ["house-speak.py", "--warm"])
    assert hs._warm_wait(io.StringIO("")) == 0                                   # not needed: ends, nothing logged
    monkeypatch.setattr(hs.sys, "argv", ["house-speak.py", "--warm"])
    assert hs._warm_wait(io.StringIO("not json\n")) == 2
    monkeypatch.setattr(hs.sys, "argv", ["house-speak.py", "--warm"])
    line = json.dumps({"argv": ["--voice", "crissa", "--text-file", "/tmp/x.txt", "--prepare-hold"]}) + "\n"
    assert hs._warm_wait(io.StringIO(line + "go\n")) is None
    assert hs.sys.argv[1:] == ["--voice", "crissa", "--text-file", "/tmp/x.txt", "--prepare-hold"]
    monkeypatch.setattr(hs.sys, "argv", ["house-speak.py", "--text", "hi"])
    assert hs._warm_wait(io.StringIO("")) is None and hs.sys.argv[1:] == ["--text", "hi"]          # not warm: today


def test_a_refused_later_post_stops_the_rest_posting(fresh):
    """(opus 11-27, the 1.0.20 gate's long-1) the line her rest joined was replaced: the service refuses the next row post
    (join_first_only); house-speak stops posting that rest (it is drawn by the player as its own line), so no later post
    can land anywhere."""
    clock = Clock(100.3)
    hub = _on_air_hub(clock)
    post, _ = _wire(hub)
    sent = []

    def counted(path, body, *t):
        sent.append(path)
        return post(path, body, *t)
    j = hs._Join(SR, "http://svc", 0.4, post=counted)
    assert j.ask(_pcm(0.6)) is True
    clock.t = 102.4
    hub.feed({"line": "M", "t0": 102.4, "sr": SR, "rows": [[102.4, base64.b64encode(_pcm(2.0)).decode()]]})
    hub.end({"line": "M", "sound_s": 2.0})
    clock.t = 104.5
    j.add(_pcm(1.0))
    assert _settle(lambda: j.dead)
    n = len(sent)
    j.add(_pcm(1.0))
    j.end()
    time.sleep(0.2)
    assert len(sent) == n and "replaced" in hs._LINE.get("join_lost", "")
    assert hub.sound.line == "M" and not hub.sound.joins


def test_line_by_name_the_ahead_rows_name_their_prepared_line_and_the_mailbox_keeps_it(fresh):
    """(opus 11-27, cause C) HOUSE_FLASHHEAD_LINE_BY_NAME=1: house-speak's ahead rows carry fh_line (the prepared line it
    scheduled) and the player's mouth mailbox keeps it as the row's third element; off = no name, two-element rows."""
    import importlib
    sys_path = str(ROOT / "lib")
    import sys
    if sys_path not in sys.path:
        sys.path.insert(0, sys_path)
    mm = importlib.import_module("mouth_mailbox")
    for on in ("0", "1"):
        fresh.setenv("HOUSE_FLASHHEAD_LINE_BY_NAME", on)
        posted = []
        a = hs._AheadPcm(SR, post=posted.append)
        a.fh_line = "prep-77-1"
        a.start(types.SimpleNamespace(air_at=time.time() + 1.0, gap_s=0.0))
        a.add(_pcm(0.5))
        assert _settle(lambda: len(posted) >= 1)
        assert ("fh_line" in posted[0]) == (on == "1")
        box = mm.MouthMailbox()
        box.ingest(dict(posted[0]))
        row = box.snapshot()["pcm"][0]
        assert (row[2:] == ["prep-77-1"]) if on == "1" else (len(row) == 2)
