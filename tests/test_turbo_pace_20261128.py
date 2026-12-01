"""(way 2 B, opus 11-28) VOICE PACING ON LONG LINES (modules/voice/scripts/crissa-turbo.py pace_ahead_s; house-speak
HOUSE_SPEAK_VOICE_PACE_S): a long line's next clip is rendered only once the sound already made is no more than N seconds
ahead of where playback can be (counted from the first sound sent). No model, no GPU: render() is a stand-in that returns
silence of a set length. Pinned: off = today (no wait, the same stats keys); on = the first clip never waits, later clips wait
while the lead is over N; the floor, a waiting next line, a "pace off" from the caller and a listener gone each end the
pacing (gone = the barge-in path); house-speak asks for it only on long lines and only with the drawn head (switchable)."""
from __future__ import annotations

import importlib.util
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VOICE = ROOT / "modules" / "voice"
sys.path.insert(0, str(VOICE))

LINE = " ".join("Sentence number %d is here for the voice to say." % i for i in range(12))


def _server(clip_s=2.0, render_s=0.0):
    spec = importlib.util.spec_from_file_location("crissa_turbo_pace", VOICE / "scripts" / "crissa-turbo.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.RT["settings"] = dict(mod.DEFAULTS)

    def render(chunk, face, seed):
        if render_s:
            time.sleep(render_s)
        return b"\x00\x00" * int(clip_s * mod.SR)
    mod.render = render
    mod._ABORT.clear()
    mod._PACE["off"], mod._PACE["waiting"] = [], 0
    return mod


def test_off_by_default_and_the_keys():
    srv = _server()
    assert srv.DEFAULTS["pace_ahead_s"] == 0.0 and srv.DEFAULTS["pace_floor_s"] == 2.0
    assert srv.pace_for({}) is None
    assert srv.pace_for({"pace_ahead_s": 8, "pace_id": "a"}) == {"ahead_s": 8.0, "floor_s": 2.0, "id": "a"}
    assert srv.pace_for({"pace_ahead_s": True}) is None                         # a bool is not a number
    assert srv.pace_for({"pace_ahead_s": 999})["ahead_s"] == 120.0
    st = srv.settings(repo_root=Path("/nonexistent"), home=Path("/nonexistent"), env={"CRISSA_TURBO_PACE_AHEAD_S": "6"})
    assert st["pace_ahead_s"] == 6.0


def test_off_the_job_is_todays():
    srv = _server()
    out = []
    t = time.perf_counter()
    stats = srv.run_job(LINE, "crissa", 1, out.append)
    assert time.perf_counter() - t < 1.0 and "paced_s" not in stats and "pace_off" not in stats
    assert stats["chunks"] == len(srv.chunks_for(LINE)) and stats["audio_s"] > 0


def test_on_later_clips_wait_while_the_lead_is_over_n_the_first_never():
    srv = _server(clip_s=2.0)
    out = []
    n = len(srv.chunks_for(LINE))
    t = time.perf_counter()
    stats = srv.run_job(LINE, "crissa", 1, out.append, pace={"ahead_s": 3.0, "floor_s": 0.0, "id": "x"})
    took = time.perf_counter() - t
    assert stats["first_audio_ms"] < 300                                         # the first clip is never held
    made = 2.0 * n
    assert took >= made - 3.0 - 2.5 - 0.5                                        # made at about playback speed after the lead
    assert stats["paced_s"] > 0 and "pace_off" not in stats and stats["audio_s"] == round(made, 2)


def test_the_wait_ends_under_the_floor():
    srv = _server()
    st = {}
    t_first = [time.perf_counter() - 10.0]                                       # 10 s played, 11 s made: 1 s ahead
    assert srv._pace_wait({"ahead_s": 8.0, "floor_s": 2.0, "id": ""}, 11.0, t_first, st) is True
    assert "pace_off" not in st                                                  # a short first clip: not yet pacing
    st = {"pace_engaged": True}
    assert srv._pace_wait({"ahead_s": 8.0, "floor_s": 2.0, "id": ""}, 11.0, t_first, st) is False
    assert "under the floor" in st["pace_off"]                                   # it fell behind after pacing began


def test_a_waiting_next_line_ends_the_pacing():
    srv = _server()
    srv._PACE["waiting"] = 1
    st = {}
    assert srv._pace_wait({"ahead_s": 1.0, "floor_s": 0.0, "id": ""}, 30.0, [time.perf_counter()], st) is False
    assert st["pace_off"] == "next line waiting"


def test_the_caller_turns_it_off_by_id_even_before_the_job_starts():
    srv = _server()
    srv.pace_off("job-1")
    st = {}
    assert srv._pace_wait({"ahead_s": 1.0, "floor_s": 0.0, "id": "job-1"}, 30.0, [time.perf_counter()], st) is False
    assert st["pace_off"] == "asked"
    st2 = {}
    assert srv._pace_wait({"ahead_s": 100.0, "floor_s": 0.0, "id": "job-2"}, 30.0, [time.perf_counter()], st2) is True


def test_a_listener_gone_while_it_waits_is_the_barge_in_path():
    srv = _server()
    st = {}
    assert srv._pace_wait({"ahead_s": 1.0, "floor_s": 0.0, "id": ""}, 30.0, [time.perf_counter()], st,
                          gone=lambda: True) is False
    assert st["pace_off"] == "listener gone" and srv._ABORT.is_set()


def test_an_abort_mid_wait_stops_the_job():
    srv = _server(clip_s=2.0)
    out = []
    threading.Timer(0.4, srv._ABORT.set).start()
    stats = srv.run_job(LINE, "crissa", 1, out.append, pace={"ahead_s": 1.0, "floor_s": 0.0, "id": ""})
    assert stats["aborted"] is True and stats["audio_s"] < 2.0 * len(srv.chunks_for(LINE))


def _speak():
    spec = importlib.util.spec_from_file_location("house_speak_pace", ROOT / "scripts" / "house-speak.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_house_speak_asks_only_on_long_drawn_lines(monkeypatch):
    monkeypatch.setenv("HOUSE_VOICE_CACHE_URL", "")
    monkeypatch.setenv("HOUSE_HEAR_HEALTH_URL", "")
    hs = _speak()
    long_line = "x" * 400
    assert hs.voice_pace_fields(long_line, env={}, drawn=True) == {}                       # off: today
    on = {"HOUSE_SPEAK_VOICE_PACE_S": "8"}
    f = hs.voice_pace_fields(long_line, env=on, drawn=True)
    assert f["pace_ahead_s"] == 8.0 and f["pace_floor_s"] == 2.0 and f["pace_id"]
    assert hs.voice_pace_fields("short line", env=on, drawn=True) == {}                    # a short line: never
    assert hs.voice_pace_fields(long_line, env=on, drawn=False) == {}                      # tiles: only by its own switch
    assert hs.voice_pace_fields(long_line, env=dict(on, HOUSE_SPEAK_VOICE_PACE_TILES="1"), drawn=False)
