"""(builder S for foreman ff, 2026-11-29) HER SPOKEN STALL FILMS (HOUSE_SPEAK_STALL_SOUND; the player's half is B1's
HOUSE_STALL_SPOKEN). His ruling: "Hang on for me." / "Okay, thanks." are rendered films of her with their own sound. For a
held piece house-speak plans a sequence (notice + stall + thanks from 3 s, a plain stall below), plays it, and plays each
item's wav on her voice sink at its starts_at (written MOUTH_LATENCY_MS + the lead dial earlier), levelled to her voice,
with her own-words gate, and NO mouth sheet; her held piece is released at lands_at; a cut-in stops the sound and posts
{op: end}. A plan without spoken clips = today's road. Both on: the spoken films win. Off = today. A fake player and a
fake sound sink; no port, no device."""
from __future__ import annotations

import array
import importlib.util
import types
import wave
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("house_speak_stall_sound", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(hs)

LOOP = {"key": "listen-screen", "frame": 9, "at": 0.0, "fps": 24.0, "frames": 240}


def _wav(path, seconds, amp=4000, sr=24000):
    a = array.array("h", [amp if (i // 60) % 2 else -amp for i in range(int(seconds * sr))])
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(a.tobytes())
    return str(path)


@pytest.fixture
def env(monkeypatch, tmp_path):
    hs._LINE.clear()
    monkeypatch.setitem(hs._WALL, "d", {"flashhead": {"loop": dict(LOOP)}})
    for k, v in (("HOUSE_SPEAK_STALL_POST", "1"), ("HOUSE_SPEAK_STALL_SOUND", "1"), ("HOUSE_SPEAK_STALL_OFF_AIR", "1"),
                 ("HOUSE_SPEAK_STORED_NOTICE", "0"), ("HOUSE_FLASHHEAD_STALL_REDRAW", "0")):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("HOUSE_SPEAK_STALL_SOUND_LEAD_MS", raising=False)
    yield tmp_path
    hs._LINE.clear()


class World:
    def __init__(self, monkeypatch, tmp, need=9.5, spoken=True, drawn_at=None):
        self.t, self.posts, self.sounds, self.gates = 0.0, [], [], []
        self.need, self.spoken = need, spoken
        self.notice = _wav(tmp / "fl-notice.wav", 1.1)
        self.thanks = _wav(tmp / "fl-thanks.wav", 0.8)
        drawn_at = need if drawn_at is None else drawn_at
        ns = types.SimpleNamespace(line="r1-2-p2", refused="", retry=lambda: False, declined="", full_chunks=None)

        def state(_p):
            if self.t < drawn_at:
                return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 0.0,
                        "hold_s": 4.2, "hold_n": 3, "hold_wait_s": round(max(0.0, need - self.t), 3)}
            return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 4.48}
        self.recues = []
        ns._get = state
        ns.recue = lambda body: (self.recues.append(dict(body)) or
                                 ({"ok": True, "recuable": True} if body.get("pin") else
                                  {"ok": True, "recued": True} if body.get("loop_clock") else {"ok": True}))
        ns.shown_s = lambda: hs._Prepared.shown_s(ns)
        self.prep = ns
        monkeypatch.setattr(hs, "_stall_post", self.player)
        monkeypatch.setattr(hs, "_stall_sound_play", self.sink)
        monkeypatch.setattr(hs, "_stored_gate", lambda text, a, u, on: self.gates.append((text, round(a, 3), on)))
        monkeypatch.setattr(hs, "_stored_sheet_post", lambda items: pytest.fail("no mouth sheet for a spoken film"))

    def player(self, body):
        self.posts.append(dict(body, at=round(self.t, 3)))
        op = body.get("op") or "plain"
        if op == "plan":
            seq = body.get("sequence") or ["stall"]
            return {"ok": True, "pick": "seq-1", "sequence": seq, "spoken": self.spoken}
        if op == "play" and body.get("sequence"):
            t = self.t
            items, at = [], t + 0.5
            for role in body["sequence"]:
                snd = {"notice": self.notice, "thanks": self.thanks}.get(role)
                frames = {"notice": 40, "stall": 99, "thanks": 30}[role]
                items.append({"key": "v2-%s-a" % role, "role": role, "starts_at": round(at, 3), "frames": frames,
                              **({"sound": snd, "sound_s": 1.1 if role == "notice" else 0.8,
                                  "text": "Hang on for me." if role == "notice" else "Okay, thanks."} if snd else {})})
                at += frames / 24.0
            self.lands = at
            return {"ok": True, "played": "seq-1", "items": items, "lands_at": round(at, 3)}
        return {"ok": True, "played": "v2-stall-keys", "lands_at": self.t + 4.6, "why": "plain"}

    def sink(self, pcm, sr, sink):
        self.sounds.append((round(self.t, 3), len(pcm) // 2 / float(sr)))
        self.t += len(pcm) / 2.0 / sr

    def wait(self):
        return hs._wait_drawn(self.prep, cap_s=3.0, chunk_s=1.12, busy=lambda: 0, clock=lambda: self.t,
                              sleep=lambda dt: setattr(self, "t", self.t + dt))


def test_notice_stall_thanks_each_sound_at_its_first_moving_frame_and_release_at_the_landing(monkeypatch, env):
    w = World(monkeypatch, env)
    waited = w.wait()
    plan = [p for p in w.posts if p.get("op") == "plan"][0]
    assert plan["sequence"] == ["notice", "stall", "thanks"]
    items = [p for p in w.posts if p.get("op") == "play"]
    assert len(items) == 1 and not [p for p in w.posts if "need_s" in p and "op" not in p]   # no plain stall asked
    lat = hs.MOUTH_LATENCY_MS / 1000.0
    notice_at, thanks_at = 0.5, 0.5 + (40 + 99) / 24.0
    assert [round(s[0] - (a - lat), 2) for s, a in zip(w.sounds, (notice_at, thanks_at))] == [0.0, 0.0]
    assert [g[0] for g in w.gates if g[2]] == ["Hang on for me.", "Okay, thanks."]        # her own words, gated
    played = hs._LINE["stall_sound_played"]
    assert [p["role"] for p in played] == ["notice", "thanks"] and all(abs(p["start_err_ms"]) < 10 for p in played)
    assert waited >= w.lands - 1e-6                                                     # released at her plate
    moved = [r for r in w.recues if r.get("loop_clock")][0]
    assert moved["loop_clock"]["frame"] == 0 and moved["loop_clock"]["at"] == pytest.approx(w.lands, abs=1e-3)


def test_a_short_wait_is_the_plain_stall_film(monkeypatch, env):
    w = World(monkeypatch, env, need=2.0)
    w.wait()
    assert [p for p in w.posts if p.get("op") == "plan"][0]["sequence"] == ["stall"] and w.sounds == []


def test_the_lead_dial_moves_the_sound_earlier(monkeypatch, env):
    monkeypatch.setenv("HOUSE_SPEAK_STALL_SOUND_LEAD_MS", "100")
    w = World(monkeypatch, env)
    w.wait()
    lat = hs.MOUTH_LATENCY_MS / 1000.0
    assert w.sounds[0][0] == pytest.approx(0.5 - lat - 0.1, abs=0.01)


def test_no_spoken_clips_is_todays_road(monkeypatch, env):
    w = World(monkeypatch, env, spoken=False)
    w.wait()
    assert w.sounds == [] and hs._LINE["stall_sound_skipped"]
    assert hs._LINE["stall_played"] == "v2-stall-keys"                                 # the plain S4 stall, as today
    assert not [p for p in w.posts if p.get("op") == "play" and p.get("sequence")]


def test_with_the_stored_lines_on_the_spoken_films_win(monkeypatch, env):
    monkeypatch.setenv("HOUSE_SPEAK_STORED_NOTICE", "1")
    monkeypatch.setattr(hs, "_stored_sequence", lambda *a, **k: pytest.fail("the stored lines must not play"))
    w = World(monkeypatch, env)
    w.wait()
    assert "win" in hs._LINE["stall_sound_wins"] and len(w.sounds) == 2


def test_a_cut_in_stops_the_sound_and_tells_the_player(monkeypatch):
    posts, killed = [], []
    monkeypatch.setattr(hs, "_stall_post", lambda body: posts.append(body) or {})
    monkeypatch.setitem(hs._SPOKEN, "on", True)
    monkeypatch.setitem(hs._SPOKEN, "proc", types.SimpleNamespace(kill=lambda: killed.append(1)))
    hs._spoken_cut("cut")
    assert killed == [1] and posts == [{"op": "end", "why": "cut"}] and hs._SPOKEN["on"] is False
    hs._spoken_cut("cut")                                                              # nothing in flight: nothing
    assert len(posts) == 1


def test_her_clip_is_never_louder_than_her_line():
    loud = array.array("h", [30000 if (i // 60) % 2 else -30000 for i in range(24000)]).tobytes()
    out = hs._stall_sound_level(loud, 24000)
    a, b = array.array("h"), array.array("h")
    a.frombytes(loud)
    b.frombytes(out)
    assert max(abs(x) for x in b) < max(abs(x) for x in a)


def test_off_is_today(monkeypatch, env):
    monkeypatch.setenv("HOUSE_SPEAK_STALL_SOUND", "0")
    w = World(monkeypatch, env)
    w.wait()
    assert not [p for p in w.posts if p.get("sequence")] and w.sounds == []
    assert not [k for k in hs._LINE if k.startswith("stall_sound")]
