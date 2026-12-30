"""Prepare and hold (2026-11-24): her first line's voice and pictures are made while his turn may still go on, and nothing
is heard, logged or painted until the bridge releases it; a cancel leaves nothing. Fakes on every side; no card, no ear."""
from __future__ import annotations

import base64
import importlib.util
import io
import json
import threading
import time
import types
from http.server import ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


S = _load("flashhead_service_prep", "scripts/flashhead-service.py")
hs = _load("house_speak_prep", "scripts/house-speak.py")
SR = 24000


class Clock:
    def __init__(self, t=0.0):
        self.t = t

    def __call__(self):
        return self.t


class Draw:
    def __init__(self):
        self.resets = 0

    def reset(self):
        self.resets += 1

    def draw(self, samples, sr):
        return [np.full((8, 8, 3), 60, np.uint8) for _ in range(28)]


def _rows(start_s, seconds, base=0.0):
    pcm = np.full(int(seconds * SR), 700, dtype="<i2").tobytes()
    return [[round(base + start_s, 4), base64.b64encode(pcm).decode("ascii")]]


def _hub(clock=None, **cfg):
    return S.Hub(25.0, 28, 448, None, dict(S.DEFAULTS, **cfg), clock=clock or Clock())


def _prep_feed(hub, seconds, line="prep-1"):
    return hub.feed({"line": line, "t0": None, "unscheduled": True, "sr": SR, "rows": _rows(0.0, seconds)})


# ---- the service ---------------------------------------------------------------------------------------------------------

def test_an_unscheduled_line_is_drawn_at_once():
    hub = _hub()
    _prep_feed(hub, 1.2)
    job = hub.next_job()
    assert job is not None and job["ci"] == 0 and job["reset"] is True
    assert hub.sound.unscheduled and hub.sound.prepared


def test_an_unscheduled_line_is_drawn_at_most_prepare_ahead_s_then_waits():
    hub, d = _hub(prepare_ahead_s=3.0), Draw()
    _prep_feed(hub, 6.0)
    while S.work_once(hub, d, 80):
        pass
    assert hub.next_ci == 3                         # 0, 1.12, 2.24 s drawn; 3.36 s would pass the cap
    st = hub.line_state("prep-1")
    assert {k: st[k] for k in ("line", "in_hand", "unscheduled", "drawn_s", "sound_s")} == {
        "line": "prep-1", "in_hand": True, "unscheduled": True, "drawn_s": 3.36, "sound_s": 6.0}
    assert st["shown_drawn_s"] == 3.36 and st["lead_chunks"] == 0      # fields added 11-25 for (a2)
    out = hub.schedule({"line": "prep-1", "t0": 500.0})
    assert out["drawn_s"] == 3.36
    assert S.work_once(hub, d, 80) and hub.next_ci == 4    # on the air: drawing goes on


def test_scheduling_sets_t0_and_the_players_own_feed_continues_the_same_line():
    hub, d = _hub(), Draw()
    _prep_feed(hub, 2.3)
    S.work_once(hub, d, 80)
    hub.schedule({"line": "prep-1", "t0": 1000.0})
    assert hub.pictures[0]["t"] == 1000.0 and hub.pictures[27]["t"] == pytest.approx(1001.08)
    # the player's slot names the line by its first stamp, and stamps its rows in wall time
    hub.feed({"line": "1000.000", "t0": 1000.0, "sr": SR, "rows": _rows(0.0, 2.3, base=1000.0)})
    assert hub.sound.line == "1000.000" and hub.next_ci == 1 and d.resets == 1
    assert [p["k"] for p in hub.pictures_after("1000.000", -1)["pictures"]][:2] == [0, 1]


def test_a_cancelled_line_leaves_nothing_and_the_next_starts_afresh():
    hub, d = _hub(), Draw()
    _prep_feed(hub, 2.3)
    S.work_once(hub, d, 80)
    assert hub.cancel({"line": "prep-1"})["dropped"] is True
    assert hub.sound is None and hub.pictures == [] and hub.next_job() is None
    hub.feed({"line": "1005.000", "t0": 1005.0, "sr": SR, "rows": _rows(0.0, 1.2, base=1005.0)})
    assert hub.next_job()["reset"] is True


def test_a_line_being_drawn_for_her_is_never_replaced_by_a_prepared_one():
    hub = _hub()
    hub.feed({"line": "900.000", "t0": 900.0, "sr": SR, "rows": _rows(0.0, 2.0, base=900.0)})
    with pytest.raises(S.BadRequest, match="busy"):
        _prep_feed(hub, 1.0)
    assert hub.sound.line == "900.000"


def test_a_prepared_line_nobody_schedules_is_dropped():
    clock = Clock(0.0)
    hub = _hub(clock, prepare_ttl_s=30.0)
    _prep_feed(hub, 1.0)
    clock.t = 31.0
    assert hub.next_job() is None and hub.sound is None


def test_the_slot_paints_from_t0_with_no_late_miss(tmp_path):
    """The whole wire: house-speak's held line feeds the service unscheduled; at release it is scheduled; the slot (which
    never saw it while held) learns of it from the player's own rows and paints its first frame at t0."""
    import flashhead_live as FL
    clock = Clock(990.0)
    hub = _hub(clock)
    hub.ready = True
    srv = ThreadingHTTPServer(("127.0.0.1", 0), S.make_handler(hub))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = "http://127.0.0.1:%d" % srv.server_address[1]
        prep = hs._Prepared(SR, url)
        prep.add(np.full(int(2.3 * SR), 500, dtype="<i2").tobytes())
        deadline = time.time() + 3
        while (hub.sound is None or hub.sound.have_s() < 2.2) and time.time() < deadline:
            time.sleep(0.01)
        assert hub.sound.unscheduled
        S.work_once(hub, Draw(), 80)
        assert prep.drawn_s() == pytest.approx(1.12)
        assert prep.schedule(1000.0)
        prep.stop()
        (tmp_path / "flashhead.json").write_text(json.dumps({"head_box": [40, 0, 100, 100], "frame_wh": [320, 180]}))
        live = FL.Live(library=tmp_path, url=url, start=False, clock=lambda: 1000.0,
                       transport=FL.HttpTransport(url, timeout=2.0))
        assert live.in_line(999.0) is False                     # nothing of the held line on the slot before it plays
        live.feed(_rows(0.0, 2.3, base=1000.0), SR)
        live.pump()
        frame = np.zeros((180, 320, 3), np.uint8)
        out, why = live.paint(frame, (80, 60, 20, 10), 1000.0 + 0.01)
        assert why == "" and live.misses == 0 and live.gens == 1
    finally:
        srv.shutdown()


# ---- house-speak ---------------------------------------------------------------------------------------------------------

def test_prepared_rows_are_stamped_from_the_lines_own_start_and_stop_at_release():
    posts = []
    prep = hs._Prepared(SR, "http://x", post=lambda path, body: posts.append((path, body)), get=lambda p: {"drawn_s": 1.12})
    prep.add(np.zeros(int(1.5 * SR), "<i2").tobytes())
    deadline = time.time() + 2
    while len(posts) < 2 and time.time() < deadline:
        time.sleep(0.01)
    assert [b["rows"][0][0] for _, b in posts] == [0.0, 1.0]
    assert all(b["unscheduled"] and b["t0"] is None and b["line"] == prep.line for _, b in posts)
    prep.stop()
    prep.add(np.zeros(SR, "<i2").tobytes())
    time.sleep(0.1)
    assert len(posts) == 2                                   # released: the player's feed carries her sound from here
    assert prep.schedule(1000.0) and posts[-1] == ("/line/schedule", {"line": prep.line, "t0": 1000.0})
    prep.cancel()
    assert posts[-1] == ("/line/cancel", {"line": prep.line})


@pytest.fixture
def held(monkeypatch, tmp_path):
    hold = {"on": True, "released": threading.Event(), "deferred": [], "prep": None, "max_s": 30.0}
    monkeypatch.setattr(hs, "_HOLD", hold)
    monkeypatch.setattr(hs, "LINE_LOG", tmp_path / "lines.jsonl")
    return hold


def test_a_held_line_writes_no_log_row_until_released(held):
    hs._line_log("start")
    assert not hs.LINE_LOG.exists() and held["deferred"] == [("start", {})]
    held["released"].set()
    hs._wait_release()
    assert json.loads(hs.LINE_LOG.read_text().splitlines()[0])["event"] == "start"


def test_the_release_word_and_the_pipe_closing(held, monkeypatch):
    hs._release_reader(io.StringIO("go\n"))
    assert held["released"].is_set()
    held["released"].clear()
    cancelled, exits = [], []
    held["prep"] = types.SimpleNamespace(cancel=lambda: cancelled.append(1))
    monkeypatch.setattr(hs.os, "_exit", lambda code: exits.append(code))
    hs._release_reader(io.StringIO(""))                     # the bridge's end closed first: cancelled, unheard
    assert cancelled == [1] and exits == [143] and not hs.LINE_LOG.exists()


def test_a_cancel_while_held_leaves_no_gate_write_no_mouth_post(held, monkeypatch):
    touched, exits = [], []
    monkeypatch.setattr(hs, "_mouth_air", lambda *a, **k: touched.append("gate"))
    monkeypatch.setattr(hs, "_mouth_cut", lambda *a, **k: touched.append("cut"))
    held["prep"] = types.SimpleNamespace(cancel=lambda: touched.append("service cancel"))

    class Exit(Exception):
        pass

    def _exit(code):
        exits.append(code)
        raise Exit()
    monkeypatch.setattr(hs.os, "_exit", _exit)
    with pytest.raises(Exit):
        hs._air_sigterm(15, None)
    assert touched == ["service cancel"] and exits == [143] and not hs.LINE_LOG.exists()


def test_the_extra_lead_goes_only_when_the_first_chunk_is_drawn(monkeypatch):
    monkeypatch.setattr(hs, "LEAD_SILENCE_MS", 1700)
    monkeypatch.setattr(hs, "_FLASHHEAD", {"ms": 1300.0})
    assert hs._release_lead(types.SimpleNamespace(drawn_s=lambda: 0.5)) == 1300.0 and hs.LEAD_SILENCE_MS == 1700
    assert hs._release_lead(types.SimpleNamespace(drawn_s=lambda: 1.12)) == 0.0
    assert hs.LEAD_SILENCE_MS == 400 and hs.flashhead_lead_ms() == 0.0 and hs.flashhead_early_on({}) is True


def test_off_is_todays_path(monkeypatch):
    monkeypatch.setattr(hs, "_HOLD", {"on": False, "released": threading.Event(), "deferred": [], "prep": None})
    t = time.time()
    hs._wait_release()                                       # returns at once
    assert time.time() - t < 0.05 and hs._prepared_for(SR) is None
    monkeypatch.setattr(hs, "_HOLD", {"on": True, "released": threading.Event(), "deferred": [], "prep": None})
    monkeypatch.setattr(hs, "_FLASHHEAD", {})
    assert hs._prepared_for(SR) is None                      # held, but the drawn head is not on: nothing prepared


def test_every_play_path_waits_for_the_release():
    src = (ROOT / "scripts" / "house-speak.py").read_text()
    for head in ("def paplay(path: Path, sink: str", "    def _play(pcm: bytes, sr: int, tag: str", "    def _play_chunks(chunks"):
        body = src.split(head, 1)[1].split("\n    def ", 1)[0].split("\ndef ", 1)[0]
        assert "_wait_release()" in body, head
    vsp = src.split("def voice_stream_play(", 1)[1].split("\ndef ", 1)[0]
    assert vsp.index("_wait_release()") < vsp.index("if slow or force_buf:") < vsp.index("speech_cm.__enter__()")
    assert vsp.index("prep.schedule(air_at - sheet_lead_s())") < vsp.index("ahead.start(air)")
    main = src.split("def main() -> int:", 1)[1]
    assert main.index("_wait_release()") < main.index("return speak_pieces(pieces, _argv_unheld(sys.argv[1:]))")
    assert hs._argv_unheld(["--voice", "crissa", "--prepare-hold"]) == ["--voice", "crissa"]


# ---- the bridge ------------------------------------------------------------------------------------------------------------

PH = _load("prepare_hold_t", "modules/ear/crissa_bridge/prepare_hold.py")
BRIDGE = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()


class _Proc:
    def __init__(self, alive=True):
        self.pid, self.alive = 4242, alive
        self.stdin = io.StringIO()

    def poll(self):
        return None if self.alive else 0


def test_the_bridge_side_is_off_by_default_and_asks_the_player():
    assert PH.on() is False
    assert PH.drawn_head_on("x", post=lambda: {"flashhead": {"on": True, "answering": True}}) is True
    assert PH.drawn_head_on("x", post=lambda: {"flashhead": {"on": True, "answering": False}}) is False
    assert PH.drawn_head_on("x", post=lambda: {}) is False
    assert PH.drawn_head_on("x", post=lambda: (_ for _ in ()).throw(OSError("down"))) is False


def test_take_releases_only_the_same_text_in_the_same_turn(monkeypatch, tmp_path):
    killed = []
    monkeypatch.setattr(PH.os, "killpg", lambda pid, sig: killed.append(pid))
    # b30 12-18: a group is signalled only for a child that leads its own group (lib/crissa_procgroup.own_group reads the
    # real process table); these stand-ins are made leaders here so the test never asks about a real pid 4242
    monkeypatch.setattr(PH._PG, "own_group", lambda pr: getattr(pr, "pid", 0))
    prep = PH.Prep()
    p = _Proc()
    prep.start("Hello there.", 7, spawn=lambda t: (p, tmp_path / "a.txt"))
    assert prep.take("Hello there.", 7) == (p, tmp_path / "a.txt") and p.stdin.getvalue() == "go\n"
    q = _Proc()
    (tmp_path / "b.txt").write_text("x")
    prep.start("Hello there.", 7, spawn=lambda t: (q, tmp_path / "b.txt"))
    assert prep.take("Hello there.", 8) is None and killed == [4242] and not (tmp_path / "b.txt").exists()
    assert q.stdin.getvalue() == ""                          # never released: never heard
    r = _Proc()
    prep.start("Hi.", 9, spawn=lambda t: (r, None))
    prep.drop()
    assert killed == [4242, 4242] and r.stdin.getvalue() == "" and prep.take("Hi.", 9) is None


def test_the_bridge_hooks_keep_todays_gate():
    run = BRIDGE.split("    def _kick_clause(clause: str) -> None:", 1)[1].split("\n    def _on_tool_info", 1)[0]
    assert run.index("prepare_hold.PREP.start(") < run.index("if not _wait_speak_quiet(token):")
    assert "if not typed_turn.TURN.text_only(token) and prepare_hold.wanted(" in run                   # 2026-11-25: drawn, or tiles (its own switch)
    after_gate = run.split("if not _wait_speak_quiet(token):", 1)[1]
    assert after_gate.index("prepare_hold.PREP.drop()") < after_gate.index('"why": "no_quiet"')
    assert after_gate.index("prepare_hold.PREP.drop()      # his continuation") < after_gate.index('"why": "continuation"')
    assert "_prep = None if not_before else prepare_hold.PREP.take(spoken, token, log=_log)" in BRIDGE
    sb = BRIDGE.split("def speak_blocking(", 1)[1]
    assert sb.index("prepare_hold.PREP.take(") < sb.index("prespeak.PRE.take(spoken, token)")
    # 12-18 (d633ea693, b30 mouth_pause): a hold that PAUSES her voice drops the prepared line too, so there are five drops: abort_mouth,
    # pause_mouth (new, deliberate), the two clause drops and the turn's end. The law pinned is that each exists, not a number alone.
    assert BRIDGE.count("prepare_hold.PREP.drop()") == 5
    assert "prepare_hold.PREP.drop()" in BRIDGE.split("def pause_mouth(", 1)[1].split("\ndef ", 1)[0]
    spawn = BRIDGE.split("def _spawn_speak(", 1)[1].split("\ndef ", 1)[0]
    assert 'cmd.append("--prepare-hold")' in spawn and "stdin=subprocess.PIPE" in spawn
