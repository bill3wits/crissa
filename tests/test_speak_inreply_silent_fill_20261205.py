"""INSIDE A REPLY HER FACE FILLS THE WAIT (house-rails-28's builder for foreman 95, 2026-12-05; HOUSE_SPEAK_INREPLY_SILENT_FILL,
default 0). His words: "She should not throw a hang on during a brief pause" / "did we ever get her to pause and swallow or
sip when loaded?" / 14:33 "I'd prefer it simply runs a flourish for falling behind" (the player then draws from every
flourish on her hub: tests/test_stall_inreply_chain_20261205.py). The foreman's ruling (95, 14:19): inside a reply (any piece after its first) a wait is filled ONLY by the
silent pause clips, chained when one does not cover it (a different clip each time, the player's 8 s gap does not apply
inside one hold), each ending on the anchor. AMENDED 14:29 (his words: "Could have a toggle for spoken pause. Some may want
the silent pauses alwyas"): the dial HOUSE_SPEAK_PAUSES=silent|spoken (else "pauses" in his Wall prefs file, else silent):
SILENT = clips only at any length (never one clip twice in a hold; no new clip past HOUSE_SPEAK_INREPLY_FILL_MAX_S, 20;
then her plate); SPOKEN = today's rule inside a reply too. Before a reply's first piece: today's 6 s rule either way. The
master switch HOUSE_SPEAK_INREPLY_SILENT_FILL unset / 0 = today, byte for byte.

FAILING FIRST from his 14:07:53 (fixture: his ~/.crissa/logs/house-speak-lines.jsonl lines 2434 and 2436, copied read-only):
P2 ("Hang on for me." + "Okay, thanks.", no clip) was chosen for a 7.3 s wait on r96778-1-p5, a later page of a reading whose
piece p4 had ended 0.093 s before p5 started. A fake player and a fake sound card on one clock; nothing plays, no port."""
from __future__ import annotations

import importlib.util
import json
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("house_speak_inreply_fill", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(hs)

FIX = json.loads((ROOT / "tests" / "fixtures" / "inreply-silent-fill-20261205" / "house-speak-1407-reading.json")
                 .read_text(encoding="utf-8"))
P4, P5 = FIX["previous_piece"], FIX["held_piece"]
LOOP = {"key": "v2-listen-screen", "frame": 37, "at": 0.0, "fps": 24.0, "frames": 259}
NOTICE = {"name": "stored:crissa-desk-v2/hang-on-for-me-c4465038", "text": "Hang on for me.", "sound_s": 1.2,
          "wav": "n.wav", "sheet": "/no"}
BACK = {"name": "stored:crissa-desk-v2/okay-thanks-ca518354", "text": "Okay, thanks.", "sound_s": 1.0, "wav": "b.wav",
        "sheet": "/no"}
POOL = {"v2-stall-sip": 89, "v2-pause-hair": 145, "v2-stall-glance": 99}       # frames at 24 a second
HIS_ENV = {"HOUSE_SPEAK_STALL_POST": "1", "HOUSE_SPEAK_STORED_NOTICE": "1", "HOUSE_SPEAK_ANNOUNCED": "1",
           "HOUSE_SPEAK_STALL_LAND": "1", "HOUSE_SPEAK_STALL_FOLLOW_LANDING": "1", "HOUSE_SPEAK_STALL_OFF_AIR": "1",
           "HOUSE_SPEAK_NOTICE_MIN_S": "6.0", "HOUSE_SPEAK_STALL_MIN_S": "2.0", "HOUSE_SPEAK_STALL_OVERRUN_S": "2.5",
           "HOUSE_SPEAK_STALL_P3_OVERRUN_S": "1.0"}         # his bridge's stall switches on 12-05 (the unit's environment)


@pytest.fixture(autouse=True)
def fresh(monkeypatch, tmp_path):
    hs._LINE.clear()
    monkeypatch.setitem(hs._WALL, "d", {"flashhead": {"loop": dict(LOOP)}})
    for k, v in HIS_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("HOUSE_WALL_PREFS", str(tmp_path / "no-prefs.json"))
    for k in ("HOUSE_SPEAK_INREPLY_SILENT_FILL", "HOUSE_SPEAK_PAUSES", "HOUSE_SPEAK_PAUSE_RUNG1_S",
              "HOUSE_SPEAK_PAUSE_RUNG2_S", "HOUSE_SPEAK_PAUSE_SHORT_FALLBACK", "HOUSE_SPEAK_INREPLY_FILL_MAX_S", "HOUSE_SPEAK_INREPLY_GAP_S",
              "HOUSE_SPEAK_STALL_SOUND", "HOUSE_FLASHHEAD_STALL_REDRAW"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(hs, "LINE_LOG", tmp_path / "logs" / "house-speak-lines.jsonl")
    yield
    hs._LINE.clear()
    hs._FH_NAME["name"] = ""


def _record(tmp_path, rows):
    p = tmp_path / "logs" / "speak-reply-pieces.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rows), encoding="utf-8")
    return p


class World:
    """His 14:07:53 piece on one clock: the drawing's forecast, the player (plan / plate / play / ask / land / status) and
    her sound card. hold = the wait until the pictures are in hand."""

    def __init__(self, monkeypatch, hold=P5["stall_need_s"], name=P5["fh_line"], t0=P5["t_process"],
                 plan_lands_in=5.8, short=None):
        self.t0 = self.t = float(t0)
        self.hold = float(hold)
        self.calls = []
        self.flight = None                     # (key, lands_at) of the clip on the glass
        self.last = None
        ns = types.SimpleNamespace(line=name, refused="", retry=lambda: False, declined="", full_chunks=None)

        def state(_path):
            left = self.t0 + self.hold - self.t
            if left > 0:
                return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 0.0,
                        "hold_s": 4.2, "hold_n": 3, "hold_wait_s": round(left, 3), "hold_due_s": round(left, 3),
                        "start_frame": 0, "start_loop": LOOP["key"]}
            return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 4.48,
                    "start_frame": 0, "start_loop": LOOP["key"]}

        def recue(body):
            self.calls.append(("recue", dict(body), round(self.t, 3)))
            if body.get("pin"):
                return {"ok": True, "recuable": True, "pinned": True}
            return {"ok": True, "recued": bool(body.get("loop_clock")), "recuable": True}
        ns._get, ns.recue = state, recue
        ns.shown_s = lambda: hs._Prepared.shown_s(ns)
        self.prep = ns
        self.plan_lands_in = plan_lands_in
        self.short = list(short or [])                 # the library's pause_short clips (empty today)
        hs._FH_NAME["name"] = name
        hs._LINE["t_process"] = float(t0)
        monkeypatch.setattr(hs, "_stall_post", self.stall)
        monkeypatch.setattr(hs, "_announce", lambda line, state, t0=None, post=None, end=None:
                            self.calls.append(("announce", line, round(self.t, 3))) or True)
        monkeypatch.setattr(hs, "_stored_audio", self.audio)
        monkeypatch.setattr(hs, "_stored_sheet_post", lambda items: None)
        monkeypatch.setattr(hs, "_stored_gate", lambda text, a, u, on: None)
        monkeypatch.setattr(hs, "_stored_pair", lambda: ((NOTICE, BACK), ""))

    def _landed(self):
        if self.flight and self.t >= self.flight[1]:
            self.last, self.flight = self.flight, None

    def stall(self, body):
        self._landed()
        op = body.get("op") or "ask"
        self.calls.append(("stall", op, dict(body), round(self.t, 3), self.flight))
        if op == "plan":
            return {"ok": True, "pick": "v2-pause-hair", "frames": 145, "fps": 24, "land": True,
                    "lands_in_s": self.plan_lands_in, "why": "reserved"}
        if op == "plate":
            return {"ok": True, "lands_at": self.t + 0.5}
        if op == "status":
            if self.flight:
                return {"playing": self.flight[0], "landed_at": None, "lands_at_now": self.flight[1]}
            return {"playing": None, "landed_at": self.last[1] if self.last else self.t, "lands_at_now": None}
        if op == "land":
            return {"ok": True, "lands_at": max(self.t + 0.5, float(body.get("at") or 0)), "loop_frame": 0}
        if op == "end":
            return {"ok": True}
        if self.flight:
            return {"ok": True, "played": None, "lands_at": None, "why": "a stall is already playing (%s)" % self.flight[0]}
        if op == "play":
            key = body["pick"]
        else:
            ch = body.get("chain") or {}
            avoid = set(ch.get("avoid") or [])
            if ch.get("rung") == "short":
                if not self.short:
                    return {"ok": True, "played": None, "lands_at": None,
                            "why": "the library names no pause_short clip on down"}
                lands = self.t + 0.5 + 48 / 24.0
                self.flight = (self.short[0], lands)
                return {"ok": True, "played": self.short[0], "lands_at": round(lands, 3), "why": "ok"}
            free = [k for k in POOL if k not in avoid and (self.last is None or k != self.last[0])]
            if not free:
                return {"ok": True, "played": None, "lands_at": None,
                        "why": "every pause clip has played in this hold (%d)" % len(POOL)}
            key = free[0]
        lands = self.t + 0.5 + POOL[key] / 24.0
        self.flight = (key, lands)
        return {"ok": True, "played": key, "lands_at": round(lands, 3), "why": "ok"}

    def audio(self, wav):
        self.calls.append(("audio", wav, round(self.t, 3)))
        self.t += {NOTICE["wav"]: NOTICE["sound_s"], BACK["wav"]: BACK["sound_s"]}[wav]

    def tick(self, dt):
        self.t += dt
        self._landed()

    def wait(self, cap_s=3.0):
        return hs._wait_drawn(self.prep, cap_s=cap_s, chunk_s=1.12, busy=lambda: 0, clock=lambda: self.t,
                              sleep=self.tick)

    def asks(self):
        return [c for c in self.calls if c[0] == "stall" and c[1] == "ask"]

    def said(self):
        return [c[1] for c in self.calls if c[0] == "audio"]


def _his_1407(tmp_path):
    """p4 of the same reply: started 14:07:45.494, ended 14:07:52.792 (0.093 s before p5 started)."""
    return _record(tmp_path, [{"name": P4["fh_line"], "pid": 1, "started": P4["t_process"], "ended": P4["ts"]}])


def test_the_fixture_is_his_1407_case():
    assert P5["stall_program"] == "P2" and P5["stall_need_s"] == pytest.approx(7.33)
    assert [s["line"].split("/")[1].split("-c")[0] for s in P5["stored_said"]] == ["hang-on-for-me", "okay-thanks"]
    assert P5["fh_line"].rsplit("-p", 1)[0] == P4["fh_line"].rsplit("-p", 1)[0]
    assert P5["t_process"] - P4["ts"] == pytest.approx(0.093, abs=1e-3)


def test_his_1407_case_is_filled_by_silent_clips_not_p2(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    _his_1407(tmp_path)
    w = World(monkeypatch)
    w.wait()
    assert w.said() == []                                   # no "Hang on for me.", no "Okay, thanks."
    assert hs._LINE.get("stall_program") != "P2" and "stored_said" not in hs._LINE
    asks = w.asks()
    assert asks and asks[0][2]["chain"] == {"hold": P5["fh_line"], "avoid": [], "n": 1, "context": "paused",
                                            "rung": "long"}
    assert hs._LINE["inreply_fill"][0]["clip"] in POOL
    assert "ended 0.09 s before" in hs._LINE["inreply"]
    # nothing left a clip before its last frame: no land / end while one was on the glass
    assert not [c for c in w.calls if c[0] == "stall" and c[1] in ("land", "end") and c[4] is not None]


def test_a_15s_wait_chains_two_different_clips_each_ending_on_the_anchor(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    monkeypatch.setenv("HOUSE_SPEAK_SENTENCE_START_CLIP", "0")           # (12-19) the in-reply chain's own two; the shipped default: the case below
    _his_1407(tmp_path)
    w = World(monkeypatch, hold=15.0)
    w.wait()
    released = w.t                                                         # the clock when her sound was released
    clips = hs._LINE["inreply_fill"]
    keys = [c["clip"] for c in clips]
    assert len(keys) == 2 and len(set(keys)) == 2, keys                  # two, different
    assert clips[1]["at"] >= clips[0]["lands_at"] - 1e-6                 # the second from the first one's anchor
    assert released >= clips[-1]["lands_at"] - 1e-6                     # her sound only after the last is on the anchor
    assert released >= w.t0 + 15.0 - 1e-6                                # and with her pictures in hand
    assert w.said() == []
    assert not [c for c in w.calls if c[0] == "stall" and c[1] in ("land", "end") and c[4] is not None]
    assert not [c for c in w.calls if c[0] == "stall" and c[1] in ("plan", "plate", "play")]   # no spoken program


def test_a_15s_wait_under_the_sentence_start_clip_chains_up_to_the_modes_three(monkeypatch, tmp_path):
    """(12-19 SENTENCE START CLIP, the shipped default; his 'we can run up to three in a row') after the in-reply chain's two the
    wait is still on: one more silent clip, a different one, from the last one's anchor; never more than three; her sound after."""
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    _his_1407(tmp_path)
    w = World(monkeypatch, hold=15.0)
    w.wait()
    released = w.t
    clips = hs._LINE["inreply_fill"]
    keys = [c["clip"] for c in clips]
    assert 2 <= len(keys) <= 3 and len(set(keys)) == len(keys), keys
    for a, b in zip(clips, clips[1:]):
        assert b["at"] >= a["lands_at"] - 1e-6                           # each from the one before's anchor
    assert released >= clips[-1]["lands_at"] - 1e-6 and released >= w.t0 + 15.0 - 1e-6
    assert w.said() == []                                                # silent


def test_a_second_clip_only_when_the_buffer_is_short(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    _his_1407(tmp_path)
    w = World(monkeypatch, hold=3.0)                                      # the pictures are in hand before the sip ends
    w.wait()
    assert [c["clip"] for c in hs._LINE["inreply_fill"]] == ["v2-stall-sip"]
    rec = hs._LINE["inreply_stall_log"]
    assert rec["second"] is False and rec["second_why"] is None


def test_silent_a_25s_wait_gives_two_clips_never_a_third_and_no_words(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_SPEAK_SENTENCE_START_CLIP", "0")           # (12-19) pins the in-reply chain's own cap of two; the mode's three: the 15 s case under the sentence start clip
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    _his_1407(tmp_path)
    w = World(monkeypatch, hold=25.0)
    w.wait(cap_s=40.0)
    assert w.said() == [] and "inreply_spoken" not in hs._LINE
    assert len(hs._LINE["inreply_fill"]) == 2                            # never a third
    assert "two clips in a row" in hs._LINE["inreply_fill_done"]
    assert not [c for c in w.calls if c[0] == "stall" and c[1] in ("land", "end") and c[4] is not None]


def test_the_cap_starts_no_clip_past_it(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_FILL_MAX_S", "3")
    _his_1407(tmp_path)
    w = World(monkeypatch, hold=25.0)
    w.wait(cap_s=40.0)
    assert len(hs._LINE["inreply_fill"]) == 1 and "cap" in hs._LINE["inreply_fill_done"] and w.said() == []


def test_the_stall_log_line(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    _his_1407(tmp_path)
    w = World(monkeypatch)
    w.wait()
    rows = [json.loads(x) for x in (tmp_path / "logs" / "tiles-bench.jsonl").read_text().splitlines()]
    assert len(rows) == 1
    r = rows[0]
    assert {"ev", "t", "line", "reply", "need_s", "clips", "buffer_before_s", "buffer_after_s", "buffer_gained_s",
            "second", "second_why", "wait_s", "fill", "by", "rung", "fallback", "chunks_before", "chunks_after"} <= set(r)
    assert r["rung"] == 3 and r["fallback"] is None and r["chunks_after"] == pytest.approx(r["buffer_after_s"] / 1.12, abs=0.01)
    assert r["ev"] == "stall" and r["line"] == P5["fh_line"] and r["reply"] == "r96778-1"
    assert r["need_s"] == pytest.approx(7.33, abs=0.05) and r["buffer_before_s"] == 0.0 and r["buffer_after_s"] > 0
    assert [c["clip"] for c in r["clips"]] == ["v2-stall-sip", "v2-pause-hair"]
    assert all(c["len_s"] > 0 for c in r["clips"])
    assert r["second"] is True and "pictures in hand" in r["second_why"]


# ---- THE PAUSE LADDER (14:5x): one test per rung, the empty pause_short role, never mid-sentence ----------------------
def test_rung_1_under_1_5_s_is_no_clip(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    _his_1407(tmp_path)
    w = World(monkeypatch, hold=1.3)
    w.wait()
    assert w.asks() == [] and w.said() == [] and "inreply_fill" not in hs._LINE
    assert not [c for c in w.calls if c[0] == "stall" and c[1] in ("plan", "plate", "play")]


def test_rung_2_plays_the_short_swallow(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    _his_1407(tmp_path)
    w = World(monkeypatch, hold=2.4, short=["v2-pause-swallow"])
    w.wait()
    assert [c["clip"] for c in hs._LINE["inreply_fill"]] == ["v2-pause-swallow"]
    assert w.asks()[0][2]["chain"]["rung"] == "short" and hs._LINE["inreply_stall_log"]["rung"] == 2


@pytest.mark.parametrize("fallback, clips, rung", [(None, [], 1), ("loop", [], 1), ("long", ["v2-stall-sip"], 3)])
def test_rung_2_with_the_empty_role_falls_back_as_chosen(monkeypatch, tmp_path, fallback, clips, rung):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    if fallback:
        monkeypatch.setenv("HOUSE_SPEAK_PAUSE_SHORT_FALLBACK", fallback)
    _his_1407(tmp_path)
    w = World(monkeypatch, hold=2.4)                                      # pause_short is empty today
    w.wait()
    assert [c["clip"] for c in hs._LINE.get("inreply_fill", [])] == clips and w.said() == []
    rec = hs._LINE["inreply_stall_log"]
    assert rec["rung"] == rung and rec["fallback"] == (fallback or "loop")


def test_rung_3_is_the_long_clip_and_the_dials_move_the_rungs(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    monkeypatch.setenv("HOUSE_SPEAK_PAUSE_RUNG2_S", "2.0")
    _his_1407(tmp_path)
    w = World(monkeypatch, hold=2.4, short=["v2-pause-swallow"])
    w.wait()
    assert w.asks()[0][2]["chain"]["rung"] == "long" and hs._LINE["inreply_stall_log"]["rung"] == 3


def test_the_fill_is_asked_only_at_a_piece_boundary():
    # never mid-sentence: the fill lives only in the wait before a piece's first sound (_wait_drawn), nowhere in the play
    src = (ROOT / "scripts" / "house-speak.py").read_text(encoding="utf-8")
    body = src.split("\ndef _wait_drawn(", 1)[1].split("\ndef ", 1)[0]
    assert src.count("_inreply_tick(prep, t0, got") == 1 and "_inreply_tick(prep, t0, got" in body


@pytest.mark.parametrize("how", ["env", "prefs"])
def test_spoken_is_todays_rule_inside_a_reply(monkeypatch, tmp_path, how):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    if how == "env":
        monkeypatch.setenv("HOUSE_SPEAK_PAUSES", "spoken")
    else:
        monkeypatch.delenv("HOUSE_SPEAK_PAUSES", raising=False)
        prefs = tmp_path / "house-wall-ascii.prefs.json"
        prefs.write_text(json.dumps({"flourish_pct": 35, "pauses": "spoken"}), encoding="utf-8")
        monkeypatch.setenv("HOUSE_WALL_PREFS", str(prefs))
    _his_1407(tmp_path)
    w = World(monkeypatch)
    w.wait()
    assert hs._LINE["stall_program"] == "P2" and w.said() == [NOTICE["wav"], BACK["wav"]]
    assert "inreply_fill" not in hs._LINE and hs._LINE["pauses"] == "spoken"


def test_the_dial_reads_env_then_his_prefs_then_silent(monkeypatch, tmp_path):
    prefs = tmp_path / "p.json"
    monkeypatch.setenv("HOUSE_WALL_PREFS", str(prefs))
    monkeypatch.delenv("HOUSE_SPEAK_PAUSES", raising=False)
    assert hs.pauses_mode() == "silent"                                  # no file: the default
    prefs.write_text(json.dumps({"pauses": "Spoken"}), encoding="utf-8")
    assert hs.pauses_mode() == "spoken"
    monkeypatch.setenv("HOUSE_SPEAK_PAUSES", "silent")
    assert hs.pauses_mode() == "silent"                                  # the env wins
    monkeypatch.setenv("HOUSE_SPEAK_PAUSES", "nonsense")
    prefs.write_text("{bad", encoding="utf-8")
    assert hs.pauses_mode() == "silent"


def test_a_first_piece_keeps_todays_6s_rule(monkeypatch, tmp_path):
    # p4 itself: the piece before it (p3, the bare wake's "Hey.") ended 4.3 s before it started: a reply's first piece
    rows = [{"name": "r96778-1-p3", "pid": 1, "started": 1796497658.468, "ended": 1796497661.164}]

    def run(on):
        hs._LINE.clear()
        if on:
            monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
        else:
            monkeypatch.delenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", raising=False)
        _record(tmp_path, rows)
        w = World(monkeypatch, name=P4["fh_line"], t0=P4["t_process"])
        w.wait()
        return w, {k: v for k, v in hs._LINE.items() if k not in ("inreply", "t_process")}
    w_on, line_on = run(True)
    w_off, line_off = run(False)
    assert line_on["stall_program"] == "P2" and w_on.said() == [NOTICE["wav"], BACK["wav"]]
    assert w_on.calls == w_off.calls and line_on == line_off
    assert hs.inreply_why(P4["fh_line"], P4["t_process"], path=tmp_path / "logs" / "speak-reply-pieces.json")[0] is False


def test_switch_off_is_today(monkeypatch, tmp_path):
    p = _his_1407(tmp_path)
    before = p.read_bytes()
    w = World(monkeypatch)
    w.wait()
    assert hs._LINE["stall_program"] == "P2" and w.said() == [NOTICE["wav"], BACK["wav"]]   # what he heard at 14:07:53
    assert "inreply" not in hs._LINE and "inreply_fill" not in hs._LINE
    assert not [c for c in w.calls if c[0] == "stall" and "chain" in c[2]]
    hs.reply_piece_note("start", name="r1-2-p3", now=1.0)
    hs.reply_piece_note("end", name="r1-2-p3", now=2.0)
    assert p.read_bytes() == before                                      # off writes no record


def test_the_record_and_the_rule(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    path = tmp_path / "logs" / "speak-reply-pieces.json"
    hs.reply_piece_note("start", name="r9-4-p1", now=100.0, pid=11)
    hs.reply_piece_note("end", name="r9-4-p1", now=103.0, pid=11)
    rows = json.loads(path.read_text())
    assert rows == [{"name": "r9-4-p1", "pid": 11, "started": 100.0, "ended": 103.0}]
    assert hs.inreply_why("r9-4-p2", 103.5, path=path)[0] is True           # within the 1.0 s gap
    assert hs.inreply_why("r9-4-p2", 104.5, path=path)[0] is False          # a new reply after his words
    assert hs.inreply_why("r9-5-p2", 103.5, path=path)[0] is False          # another turn (token)
    assert hs.inreply_why("r9-4-p2-s2", 200.0, path=path)[0] is True        # a later part of one piece
    hs.reply_piece_note("start", name="r9-4-p2", now=110.0, pid=12)          # a prespoken piece still running
    assert hs.inreply_why("r9-4-p3", 112.0, path=path, alive=lambda pid: pid == 12)[0] is True
    assert hs.inreply_why("r9-4-p3", 112.0, path=path, alive=lambda pid: False)[0] is False   # killed, never ended
    assert hs.inreply_why("", 1.0, path=path)[0] is False
