"""Demo mode v2: only his recorded voice (build 25). Stand-in wavs are made here, in tmp; his real ones never are."""
import importlib.util
import json
import sys
import wave
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))

import demo_his_voice as hv  # noqa: E402


def _wav(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x01\x00" * 1600)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(hv, "recordings_dir", lambda: tmp_path / "his-voice")
    monkeypatch.setattr(hv, "search_dirs", lambda: [tmp_path / "his-voice"])
    monkeypatch.setattr(hv.live, "OUT_DIR", tmp_path / "out")
    return tmp_path


CFG = {"gap_s": 0, "reply_limit_s": 5, "beats": [
    {"id": "a", "ask": "show me genesis one", "expect": {"display": True, "read_shown": True}},
    {"id": "b", "ask": "remember that it is friday", "expect": {"tools": ["remember"]}},
]}


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def _room(clock, script, **kw):
    """script: list per ask of the rows the ear logs after that ask."""
    calls = {"post": [], "open": 0, "close": 0}
    queue = []

    def post(pcm, rate):
        calls["post"].append((len(pcm), rate))
        queue.extend(script[len(calls["post"]) - 1])

    def poll():
        out = list(queue)
        queue.clear()
        return out

    room = hv.Room(post=post, poll=poll, open_session=lambda: calls.__setitem__("open", calls["open"] + 1),
                   close_session=lambda: calls.__setitem__("close", calls["close"] + 1),
                   sleep=clock.sleep, now=clock.now, log=lambda *a: calls.setdefault("log", []).append(a), **kw)
    return room, calls


GOOD_A = [{"event": "display_tool", "name": "display"}, {"event": "read_from_shown"},
          {"event": "reply", "reply": "In the beginning"}]
GOOD_B = [{"event": "own_tool", "name": "remember"}, {"event": "reply", "reply": "Saved."}]


def test_beats_go_to_the_ear_path_and_nothing_else(env):
    for b in CFG["beats"]:
        _wav(env / "his-voice" / f"{b['id']}.wav")
    room, calls = _room(Clock(), [GOOD_A, GOOD_B])
    res = hv.run_lap(CFG, room)
    assert len(calls["post"]) == 2 and calls["post"][0][1] == 16000
    assert all(r["ok"] for r in res["rows"])
    assert calls["close"] == 1


def test_room_has_no_announcer_notes_play_or_cue():
    r = hv.Room()
    for name in ("say", "play", "show_note", "cue", "screen", "speak_crissa", "clear_pages"):
        assert not hasattr(r, name)


def test_a_beat_with_no_recording_is_skipped_with_a_plain_log(env):
    _wav(env / "his-voice" / "b.wav")
    room, calls = _room(Clock(), [GOOD_B])
    res = hv.run_lap(CFG, room)
    assert res["rows"][0]["skipped"] == "no recording"
    assert len(calls["post"]) == 1
    assert any("no recording" in str(a) for a in calls["log"])
    assert [m["id"] for m in hv.missing(CFG)] == ["a"]


def test_next_beat_waits_until_her_reply_has_finished(env):
    for b in CFG["beats"]:
        _wav(env / "his-voice" / f"{b['id']}.wav")
    clock = Clock()
    busy = {"n": 0}
    order = []

    def idle():
        order.append("idle")
        busy["n"] += 1
        return "she is speaking" if (len(order) > 0 and busy["n"] in (2, 3)) else ""

    room, calls = _room(clock, [GOOD_A, GOOD_B], idle=idle)
    hv.run_lap(CFG, room)
    assert len(calls["post"]) == 2
    assert clock.t >= 1.0           # the second ask waited at least two half-second polls


def test_not_idle_past_the_limit_is_logged_not_asked(env):
    _wav(env / "his-voice" / "a.wav")
    cfg = {**CFG, "idle_wait_s": 1, "beats": CFG["beats"][:1]}
    room, calls = _room(Clock(), [GOOD_A], idle=lambda: "she is speaking")
    res = hv.run_lap(cfg, room)
    assert res["rows"][0]["skipped"] == "not idle" and calls["post"] == []


def test_unanswered_beat_is_logged_not_retried(env):
    _wav(env / "his-voice" / "a.wav")
    cfg = {**CFG, "reply_limit_s": 2, "beats": CFG["beats"][:1]}
    room, calls = _room(Clock(), [[]])
    res = hv.run_lap(cfg, room)
    assert len(calls["post"]) == 1 and res["rows"][0]["ok"] is False
    assert res["rows"][0]["checks"]["answered"] is False


def test_kill_file_stops_at_a_beat_boundary(env):
    for b in CFG["beats"]:
        _wav(env / "his-voice" / f"{b['id']}.wav")
    state = {"n": 0}

    def killed():
        state["n"] += 1
        return state["n"] > 1          # alive for beat one, killed before beat two

    room, calls = _room(Clock(), [GOOD_A, GOOD_B], killed=killed)
    res = hv.run_lap(CFG, room)
    assert res["stop"] == "kill file" and len(calls["post"]) == 1 and len(res["rows"]) == 1


def test_grading_is_silent_and_checks_order_and_tools():
    g = hv.grade({"display": True, "read_shown": True}, [{"event": "read_from_shown"}, {"event": "display_tool"}], "x")
    assert g["checks"]["shown_before_read"] is False and not g["ok"]
    g = hv.grade({"tools_any": ["recall", "read_source"]}, [{"event": "own_tool", "name": "recall"}], "x")
    assert g["ok"]


def test_switch_defaults_on_and_zero_is_the_old_lap():
    assert hv.on({}) is True
    assert hv.on({"CRISSA_DEMO_HIS_VOICE": "0"}) is False
    assert hv.on({"CRISSA_DEMO_HIS_VOICE": "off"}) is False


def test_shipped_beats_are_well_formed_and_hold_no_recordings():
    cfg = hv.settings()
    assert cfg["beats"] and all(b["id"] and b["ask"] for b in cfg["beats"])
    assert not list((ROOT / "config").glob("**/*.wav"))
    assert not list(ROOT.glob("tests/**/his-voice*"))


def test_check_take_reports_what_the_ear_heard_and_voice_id(env):
    b = CFG["beats"][0]
    _wav(env / "his-voice" / "a.wav")
    ok = hv.check_take(b, lambda p: {"text": "Show me Genesis one", "person_id": "user", "stamp": {"voice_emb_sim": 0.8}})
    assert ok["ok"] and ok["voice_id_ok"] and ok["overlap"] == 1.0
    bad = hv.check_take(b, lambda p: {"text": "show me", "person_id": None, "stamp": {}})
    assert not bad["ok"] and bad["why"] == "voice ID did not pass"
    other = hv.check_take(b, lambda p: {"text": "something else", "person_id": "user", "stamp": {"voice_emb_sim": 0.9}})
    assert other["why"] == "the ear heard other words"
    assert hv.check_take(CFG["beats"][1], lambda p: {})["why"] == "no recording"


def _script():
    spec = importlib.util.spec_from_file_location("xspaces_live_script", ROOT / "scripts" / "xspaces-live.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_fresh_install_with_no_recordings_says_nothing_to_play(env, monkeypatch, capsys):
    mod = _script()
    monkeypatch.setattr(mod, "PID_FILE", env / "pid")
    monkeypatch.setattr(hv, "settings", lambda path=None: CFG)
    rc = mod.hv_main(hv, type("A", (), {"once": True, "laps": 0})())
    out = capsys.readouterr().out
    assert rc == 4 and "nothing to play" in out and not (env / "pid").exists()


def test_recordings_helper_lists_missing_with_paths(env, monkeypatch, capsys):
    mod = _script()
    monkeypatch.setattr(hv, "settings", lambda path=None: CFG)
    assert mod.hv_recordings(hv) == 0
    out = capsys.readouterr().out
    assert "missing: a" in out and str(env / "his-voice" / "a.wav") in out


def test_script_check_runs_on_a_stand_in(env, monkeypatch, capsys):
    mod = _script()
    for b in CFG["beats"]:
        _wav(env / "his-voice" / f"{b['id']}.wav")
    monkeypatch.setattr(hv, "settings", lambda path=None: CFG)
    stand_in = {"a": "show me genesis one", "b": "remember that it is friday"}
    rc = mod.hv_check(hv, lambda p: {"text": stand_in[Path(p).stem], "person_id": "user", "stamp": {}})
    rows = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert rc == 0 and all(r["ok"] for r in rows)
