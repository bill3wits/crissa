"""THE RELIEF VALVE, PHASE 1 (house-rails-28's builder for foreman 95, 2026-12-05; HOUSE_RELIEF_VALVE, default 0; the
paragraph cut HOUSE_RELIEF_VALVE_PARAGRAPH_CUT, its own switch; share DESIGN-20261205-relief-valve.md, its 16:xx block).
His words: "Short pause can be the hold at anchor loop is fine for paragraph or chapter end even better. Can you insert that
hold loop for the right amount of time and use it to stay ahead without water or cough?" / "The others can come anywhere
but prefer periods and commas in that order. If we can make it to next chapter or paragraph, then use hold to make up time
unnoticeably" / "With foresite seems during a broadcast we could keep turns at bay by running hold loop a bit longer or more
times in advance but not sure if that is prediction or reavtion".

One fixture per rung of the ONE decision (paragraph reachable -> the hold there and no clip; a period -> a clip at the
period; only a comma -> a clip at the comma; nothing -> a clip now), the prediction on a known text (need = S x (rho - 1)
less the bank), the brain-written one-piece forecast, the exact-time hold through house-speak's wait on one fake clock (the
hold left at the moment its bank is back over the floor, never at a clip's end), the service's and the player's halves, the
bridge's paragraph cut, and the OFF twin (the same calls, the same release, the same line log with the switch unset). No
port, no unit, no card, nothing aloud."""
from __future__ import annotations

import base64
import importlib.util
import json
import sys
import types
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import relief_valve as rv  # noqa: E402

_s = importlib.util.spec_from_file_location("house_speak_relief_valve", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(hs)

R512_FULL, R512_SMALL, R_WRITING = 1.07, 0.84, 1.31      # his log's rates (share DESIGN-20261205-relief-valve.md, section 1)
FLOOR = 2.24


def _pts(*pairs):
    return [{"t": float(t), "kind": k} for t, k in pairs]


# ---- the rungs (rv._decide: WHERE a pause goes; whether it is worth taking is rv.decide's gate, tested below) ---------------

def test_rung1_a_reachable_paragraph_end_means_no_pause_now_and_the_hold_there():
    # mid-paragraph, the paragraph's end 80 s on is in reach with 8 s in hand at 1.07: nothing now, no clip
    d = rv._decide(_pts((0, "period"), (40, "period"), (80, "paragraph")), 8.0, R512_FULL, known=True, floor=FLOOR)
    assert d["act"] == "none" and d["wait_for"] == "paragraph" and d["margin_s"] > 0
    # at that paragraph end: the HOLD, sized for the next paragraph (150 s), how predicted, never a clip
    d = rv._decide(_pts((0, "paragraph"), (45, "period"), (150, "paragraph")), 3.0, R512_FULL, known=True,
                  para_s=150.0, floor=FLOOR)
    assert d["act"] == "hold" and d["at"] == "paragraph" and d["how"] == "predicted"
    target = min(FLOOR + 150 * (1 - 1 / R512_FULL), 10.0)                 # capped at the service's 10 s
    assert d["hold_s"] == pytest.approx(rv.hold_for(target, 3.0, R512_FULL), abs=1e-3)


def test_rung2_a_period_gets_an_action_clip_at_the_period():
    # brain-written, 3 s in hand, the piece's end (a period, 40 s on) is NOT in reach: a clip here, at this period
    d = rv._decide(_pts((0, "period"), (40, "period")), 3.0, R512_FULL, known=False, floor=FLOOR)
    assert d["act"] == "clip" and d["at"] == "period" and d["how"] == "reacted" and d["margin_s"] >= 0


def test_rung3_only_a_comma_gets_the_clip_at_the_comma():
    # this open is a comma (a long sentence cut there), the period after it is out of reach
    d = rv._decide(_pts((0, "comma"), (30, "period")), 2.5, R512_FULL, known=False, floor=FLOOR)
    assert d["act"] == "clip" and d["at"] == "comma"


def test_rung3_a_period_in_reach_wins_over_the_comma_here():
    d = rv._decide(_pts((0, "comma"), (10, "period"), (60, "period")), 5.0, R512_FULL, known=False, floor=FLOOR)
    assert d["act"] == "none" and d["wait_for"] == "period" and d["wait_t"] == 10.0


def test_rung4_nothing_in_reach_means_a_clip_now_anywhere():
    d = rv._decide(_pts((0, "anywhere"), (30, "period")), 1.0, R512_FULL, known=False, floor=FLOOR)
    assert d["act"] == "clip" and d["at"] == "anywhere"


def test_the_drawing_keeps_up_no_pause_at_any_rung():
    for rho in (R512_SMALL, 0.80, 1.0):
        for pts in (_pts((0, "paragraph")), _pts((0, "period"), (40, "period")), _pts((0, "anywhere"))):
            assert rv.decide(pts, 0.0, rho, known=True, para_s=200.0)["act"] == "none"


def test_an_action_clip_never_at_a_paragraph_end_when_the_hold_would_do():
    d = rv._decide(_pts((0, "paragraph"), (40, "period")), 1.0, R512_FULL, known=False, para_s=40.0, floor=FLOOR)
    assert d["act"] == "hold" and d["at"] == "paragraph" and d["how"] == "reacted"


# ---- the prediction on a known text ---------------------------------------------------------------------------------------

def test_need_is_speech_times_rho_minus_one_less_the_bank():
    assert rv.need_s(150.0, 1.07, 0.0) == pytest.approx(150 * 0.07)
    assert rv.need_s(150.0, 1.07, 3.0) == pytest.approx(150 * 0.07 - 1.07 * 3.0)          # each second banked
    assert rv.need_s(150.0, 1.07, 3.0, FLOOR) == pytest.approx(150 * 0.07 - 1.07 * (3.0 - FLOOR))
    assert rv.need_s(150.0, 0.84, 0.0) == 0.0 and rv.need_s(10.0, 1.07, 20.0) == 0.0


def test_a_known_paragraph_is_sized_from_its_own_length():
    lead = "Pulling up Genesis chapter one for you."
    para1 = "In the beginning God created the heaven and the earth. " * 20           # 1100 characters
    para2 = "And God said, Let there be light: and there was light. " * 40           # the next paragraph
    text = lead + "\n\n" + para1.strip() + "\n\n" + para2.strip()
    piece = para1[:700].rsplit(". ", 1)[0] + "."
    p = rv.points_for(piece, text, known=True)
    assert p["located"] and p["points"][0]["kind"] == "paragraph"
    assert p["para_s"] == pytest.approx(len(para1.strip()) / 16.5, abs=0.2)
    assert [x["kind"] for x in p["points"]].count("paragraph") >= 3        # this open, its end, the one after
    d = rv._decide(p["points"], 1.12, R512_FULL, known=True, para_s=p["para_s"], floor=FLOOR)
    assert d["act"] == "hold" and d["how"] == "predicted"
    assert d["need_s"] == pytest.approx(rv.need_s(p["para_s"], R512_FULL, 1.12, FLOOR), abs=1e-3)
    assert d["hold_s"] == pytest.approx(d["need_s"], abs=1e-3)              # under the cap: exactly the need


def test_a_chapter_over_the_cap_takes_a_second_hold_at_a_period_inside():
    """Genesis 1 (3,866 characters, one paragraph on bible-api: 234 s) at 512 full: more than one hold can bank."""
    S = 3866 / 16.5
    d = rv._decide(_pts((0, "paragraph"), (45, "period"), (S, "paragraph")), 1.12, R512_FULL, known=True, para_s=S,
                  floor=FLOOR, cap_bank_s=9.44)
    assert d["act"] == "hold" and d["short_s"] > 0 and d["target_bank_s"] == pytest.approx(9.44, abs=0.01)
    # later, inside the paragraph, its end out of reach: on a KNOWN text the pause there is the hold again, at a period
    d2 = rv._decide(_pts((0, "period"), (45, "period"), (S - 120, "paragraph")), 2.6, R512_FULL, known=True,
                   floor=FLOOR, cap_bank_s=9.44)
    assert d2["act"] == "hold" and d2["at"] == "period" and d2["how"] == "predicted"


def test_brain_written_is_the_one_piece_forecast():
    text = ("First sentence of hers, written as she goes. " * 10).strip() + "\n\n" + "More later. " * 30
    piece = ("First sentence of hers, written as she goes. " * 10).strip()
    p = rv.points_for(piece, text, known=False)
    assert all(x["t"] <= p["piece_s"] + 1e-6 for x in p["points"])         # nothing past this piece is seen
    pk = rv.points_for(piece, text, known=True)
    assert max(x["t"] for x in pk["points"]) > pk["piece_s"]
    d = rv._decide(p["points"], 1.0, 1.2, known=False, para_s=p["para_s"], floor=FLOOR)
    assert d["how"] == "reacted"


def test_the_forecast_never_uses_the_writing_rate_after_the_tail():
    rho, _ = rv.forecast_rho(R512_SMALL, [1.31, 1.32], writing=False)
    assert rho == pytest.approx(1.31, abs=0.02)                             # something else on the card: the recent median
    rho, why = rv.forecast_rho(R512_SMALL, [], writing=True, speech=45.0)
    assert R512_SMALL < rho < 0.9 and "writes" in why                      # 3 s of 45 at the writing rate, not all of it


def test_repeats_and_the_exact_time():
    assert rv.repeats(8.9, 4.1) == 3 and rv.repeats(4.1, 4.1) == 1 and rv.repeats(8.9, 4.1, "loop") == 1


def test_kinds_in_a_text():
    t = "One. Two, three\n\nChapter 2\n\nFour five."
    assert rv.kind_before(t, t.index("Two")) == "period"
    assert rv.kind_before(t, t.index("three")) == "comma"
    assert rv.kind_before(t, t.index("Chapter")) == "paragraph"
    assert rv.kind_before(t, t.index("Four")) == "paragraph"
    assert rv.kind_before(t, t.index("five")) == "anywhere"
    assert rv.paragraph_ends(t) == [t.index("\n\n"), len(t)]             # the heading opens the next paragraph


def test_the_log_fields():
    d = rv.decide(_pts((0, "paragraph")), 0.0, R512_FULL, known=True, para_s=60.0, floor=FLOOR)
    f = rv.log_fields(d)
    assert f["by"] == "valve" and f["at"] == "paragraph" and f["how"] == "predicted"


# ---- house-speak: the exact-time hold on one fake clock ---------------------------------------------------------------------

LOOP = {"key": "v2-listen-screen", "frame": 37, "at": 0.0, "fps": 24.0, "frames": 259}
HIS_ENV = {"HOUSE_SPEAK_STALL_POST": "1", "HOUSE_SPEAK_ANNOUNCED": "1", "HOUSE_SPEAK_STALL_LAND": "1",
           "HOUSE_SPEAK_STALL_FOLLOW_LANDING": "1", "HOUSE_SPEAK_STALL_OFF_AIR": "1", "HOUSE_SPEAK_STALL_MIN_S": "2.0",
           "HOUSE_SPEAK_INREPLY_SILENT_FILL": "1"}
HOLD_FRAMES = 98                                   # a 4.1 s hold clip at 24 a second
POOL = {"v2-stall-glance": 99, "v2-pause-fist": 120}
NAME, PREV = "r96778-1-p5", "r96778-1-p4"
T0 = 1796497672.8
LEAD = "Pulling up Genesis chapter one for you."
PARA = ("And God said, Let there be light: and there was light. And God saw the light, that it was good. " * 20).strip()
PIECE = PARA[:740].rsplit(". ", 1)[0] + "."


@pytest.fixture(autouse=True)
def fresh(monkeypatch, tmp_path):
    hs._LINE.clear()
    monkeypatch.setitem(hs._WALL, "d", {"flashhead": {"loop": dict(LOOP)}})
    for k in ("HOUSE_RELIEF_VALVE", "HOUSE_RELIEF_VALVE_LONG", "HOUSE_RELIEF_VALVE_MAX_S", "HOUSE_SPEAK_PAUSES",
              "HOUSE_RELIEF_VALVE_SPACING_S", "HOUSE_SPEAK_STALL_SOUND", "HOUSE_FLASHHEAD_STALL_REDRAW",
              "HOUSE_STALL_START_FOLLOWS_GLASS", "HOUSE_STALL_FOLLOW_GLASS_HOLD", "HOUSE_STALL_FOLLOW_GLASS_HOLD_MAX_S",
              "HOUSE_STALL_FOLLOW_GLASS_LATE_S", "HOUSE_RELIEF_VALVE_BUYS_MIN_S", "HOUSE_SPEAK_PAUSE_RUNG1_S",
              "HOUSE_RELIEF_VALVE_WORTH"):
        monkeypatch.delenv(k, raising=False)
    for k, v in HIS_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("HOUSE_WALL_PREFS", str(tmp_path / "no-prefs.json"))
    monkeypatch.setattr(hs, "LINE_LOG", tmp_path / "logs" / "house-speak-lines.jsonl")
    (tmp_path / "logs").mkdir(parents=True, exist_ok=True)
    (tmp_path / "logs" / "speak-reply-pieces.json").write_text(json.dumps(
        [{"name": PREV, "pid": 1, "started": T0 - 7.3, "ended": T0 - 0.09}]), encoding="utf-8")
    yield
    hs._LINE.clear()
    hs._FH_NAME["name"] = ""
    hs._PIECE_TEXT["text"] = ""


def _known(tmp_path, turn="r96778-1", text=None, t=T0):
    (tmp_path / "logs" / "relief-valve-known.json").write_text(json.dumps(
        {"t": t, "turn": turn, "known": True, "title": "Genesis 1", "text": text or (LEAD + "\n\n" + PARA)}),
        encoding="utf-8")


class World:
    """One held piece at its open: the drawing banks pictures at 1/rho a second from one chunk in hand (never past the
    service's cap), the player plays and lands clips, her sound card is the clock."""

    def __init__(self, monkeypatch, rho=R512_FULL, writing=None, valve_state=True, cap=10.0, start_bank=1.12, recent=(),
                 quiet=None):
        self.t = self.t0 = T0
        self.rho, self.cap, self.start_bank = rho, cap, start_bank
        self.start_frame = 0
        self.calls, self.flight, self.last, self.posts = [], None, None, []
        ns = types.SimpleNamespace(line=NAME, refused="", retry=lambda: False, declined="", full_chunks=None)
        self.ahead = 0.0

        def state(_path):
            cap_now = max(self.start_bank + 1.12, self.ahead) if self.ahead else self.start_bank + 1.12 * 2
            bank = min(cap_now, self.start_bank + (self.t - self.t0) / self.rho)
            d = {"line": ns.line, "in_hand": True, "sound_s": 44.0, "lead_chunks": 0, "shown_drawn_s": round(bank, 3),
                 "start_frame": self.start_frame, "start_loop": LOOP["key"]}
            if valve_state:
                q = rho if quiet is None else quiet
                d["valve"] = {"dec": "full", "size": 512, "quiet_s": round(1.12 * q, 3), "rho_quiet": q,
                              "recent_rho": list(recent), "writing": writing, "cap_bank_s": cap, "ahead_s": self.ahead}
            return d

        def post(path, body):
            self.posts.append((path, dict(body), round(self.t, 3)))
            if path == "/line/valve":
                self.ahead = float(body["ahead_s"])
            return {"ok": True}
        ns._get, ns._post = state, post
        ns.recue = lambda body: {"ok": True, "recuable": True}
        ns.shown_s = lambda: hs._Prepared.shown_s(ns)
        self.prep = ns
        hs._FH_NAME["name"] = NAME
        hs._LINE["t_process"] = T0
        hs._PIECE_TEXT["text"] = PIECE
        monkeypatch.setattr(hs, "_stall_post", self.stall)
        monkeypatch.setattr(hs, "_announce", lambda *a, **k: True)

    def _landed(self):
        if self.flight and self.t >= self.flight[1]:
            self.last, self.flight = self.flight, None

    def stall(self, body):
        self._landed()
        op = body.get("op") or "ask"
        self.calls.append(("stall", op, json.loads(json.dumps(body)), round(self.t, 3), self.flight))
        if op == "status":
            if self.flight:
                return {"playing": self.flight[0], "landed_at": None, "lands_at_now": self.flight[1]}
            return {"playing": None, "landed_at": self.last[1] if self.last else self.t, "lands_at_now": None}
        if op == "land":
            la = max(self.t + 0.5, float(body.get("at") or 0))
            self.flight = ("land", la)
            return {"ok": True, "lands_at": la, "loop_frame": 0}
        if op in ("end", "plate", "plan"):
            return {"ok": True}
        if self.flight:
            return {"ok": True, "played": None, "why": "a stall is already playing"}
        ch = body.get("chain") or {}
        v = ch.get("valve") or {}
        if v.get("key"):
            n = HOLD_FRAMES
            reps = rv.repeats(float(v.get("hold_s") or 0), n / 24.0, v.get("long") or "repeat")
            lands = self.t + 0.5 + reps * n / 24.0
            self.flight = (v["key"], lands)
            return {"ok": True, "played": v["key"], "lands_at": round(lands, 3), "chain": True,
                    "valve": {"planned": True, "reps": reps, "clip_s": n / 24.0}}
        free = [k for k in POOL if k not in set(ch.get("avoid") or [])]
        key = free[0]
        lands = self.t + 0.5 + POOL[key] / 24.0
        self.flight = (key, lands)
        return {"ok": True, "played": key, "lands_at": round(lands, 3)}

    def tick(self, dt):
        self.t += dt
        self._landed()

    def wait(self, cap_s=3.0):
        out = hs._wait_drawn(self.prep, cap_s=cap_s, chunk_s=1.12, busy=lambda: 0, clock=lambda: self.t, sleep=self.tick)
        return out

    def asks(self):
        return [c for c in self.calls if c[0] == "stall" and c[1] == "ask"]


def test_his_known_paragraph_gets_the_hold_for_the_exact_time(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BUYS_MIN_S", "0")            # the hold / clip mechanics: no worth gate
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    _known(tmp_path)
    w = World(monkeypatch)
    w.wait()
    v = hs._LINE["relief_valve"]
    assert v["act"] == "hold" and v["at"] == "paragraph" and v["how"] == "predicted" and v["known"] is True
    asks = w.asks()
    assert len(asks) == 1 and asks[0][2]["chain"]["valve"]["key"] == "v2-pause-hold"      # the hold, no prop
    assert ("/line/valve", {"line": NAME, "ahead_s": pytest.approx(v["target_bank_s"] + 1.12, abs=1e-3)}) == \
        tuple(w.posts[0][:2])
    # EXACT: released when the bank is back over the floor (+ the land's fade), not at the clip's (repeated) end
    reps = asks[0][2]["chain"]["valve"]["hold_s"] / (HOLD_FRAMES / 24.0)
    released = w.t
    bank_at = w.t0 + (v["target_bank_s"] - 1.12) * R512_FULL
    assert released == pytest.approx(bank_at + 0.5, abs=0.6)
    assert released < w.t0 + 0.5 + max(1, int(np.ceil(reps))) * HOLD_FRAMES / 24.0 - 0.5 or reps <= 1
    lands = [c for c in w.calls if c[0] == "stall" and c[1] == "land"]
    assert len(lands) == 1                                               # left by the land, onto the piece's own frame
    row = json.loads((tmp_path / "logs" / "tiles-bench.jsonl").read_text().splitlines()[-1])
    assert row["by"] == "valve" and row["at"] == "paragraph" and row["how"] == "predicted" and row["planned"] is True
    assert row["ev"] == "stall" and row["reply"] == "r96778-1"


def test_a_hold_longer_than_the_clip_repeats_it(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BUYS_MIN_S", "0")            # the hold / clip mechanics: no worth gate
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    _known(tmp_path)
    w = World(monkeypatch)
    w.wait()
    hold_s = w.asks()[0][2]["chain"]["valve"]["hold_s"]
    assert hold_s > HOLD_FRAMES / 24.0 and w.asks()[0][2]["chain"]["valve"]["long"] == "repeat"


def test_brain_written_reacts_with_an_action_clip_never_the_hold(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BUYS_MIN_S", "0")            # the hold / clip mechanics: no worth gate
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")                       # no known record: her brain wrote it
    w = World(monkeypatch, rho=R_WRITING, writing=True, quiet=R512_FULL)
    w.wait()
    v = hs._LINE["relief_valve"]
    assert v["how"] == "reacted" and v["act"] == "clip" and v["at"] == "period" and v["known"] is False
    ch = w.asks()[0][2]["chain"]
    assert ch["valve"]["key"] == "" and "v2-pause-hold" in ch["avoid"]


def test_the_spacing_rule_for_reacted_pauses(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BUYS_MIN_S", "0")            # the hold / clip mechanics: no worth gate
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    (tmp_path / "logs" / "relief-valve-state.json").write_text(json.dumps({"last_reacted_at": T0 - 60}))
    w = World(monkeypatch, rho=R_WRITING, writing=True, quiet=R512_FULL)
    w.wait()
    assert hs._LINE["relief_valve"]["act"] == "none" and hs._LINE["relief_valve"]["skip"] == "spacing"


def test_the_reply_first_piece_keeps_its_guards(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    (tmp_path / "logs" / "speak-reply-pieces.json").write_text("[]")
    _known(tmp_path)
    w = World(monkeypatch)
    w.wait()
    assert hs._LINE["relief_valve"]["act"] == "none" and not w.posts


def test_another_turns_record_is_not_this_ones(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    _known(tmp_path, turn="r96778-0")
    w = World(monkeypatch, rho=R512_SMALL)
    w.wait()
    assert hs._LINE["relief_valve"]["known"] is False


def _run_off(monkeypatch, tmp_path, with_valve_bits):
    hs._LINE.clear()
    if with_valve_bits:
        _known(tmp_path)
    else:
        (tmp_path / "logs" / "relief-valve-known.json").unlink(missing_ok=True)
    w = World(monkeypatch, valve_state=with_valve_bits)
    w.wait()
    keep = {k: v for k, v in hs._LINE.items() if k not in ("t_process",)}
    return [c[:4] for c in w.calls], w.posts, round(w.t, 6), json.dumps(keep, sort_keys=True, default=str)


def test_off_twin_same_behaviour_byte_for_byte(monkeypatch, tmp_path):
    """HOUSE_RELIEF_VALVE unset: the service's valve figures and a known record change nothing at all."""
    a = _run_off(monkeypatch, tmp_path, False)
    b = _run_off(monkeypatch, tmp_path, True)
    assert a == b
    assert "relief_valve" not in hs._LINE and not b[1]
    assert not (tmp_path / "logs" / "tiles-bench.jsonl").exists()


# ---- the drawing service's half ------------------------------------------------------------------------------------------

_f = importlib.util.spec_from_file_location("flashhead_service_valve", ROOT / "scripts" / "flashhead-service.py")
FS = importlib.util.module_from_spec(_f)
_f.loader.exec_module(FS)


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def _hub(on: bool):
    hub = FS.Hub(25.0, 28, 512, None, dict(FS.DEFAULTS, queued_ahead=True, relief_valve=on, fast_vae=False), clock=Clock(1000.0))   # (12-22) stock quiet times
    hub.ready = True
    a = np.full(24000 * 20, 3000, "<i2")
    hub.feed({"line": "r5-0-p2", "unscheduled": True, "sr": 24000,
              "rows": [[0.0, base64.b64encode(a.tobytes()).decode("ascii")]]})
    return hub


def test_service_valve_fields_only_with_the_switch(monkeypatch):
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    off, on = _hub(False), _hub(True)
    assert "valve" not in off.line_state("r5-0-p2")
    v = on.line_state("r5-0-p2")["valve"]
    assert v["dec"] == "full" and v["rho_quiet"] == pytest.approx(1.22 / 1.12, abs=1e-3) and v["cap_bank_s"] == 10.0
    assert off.valve({"line": "r5-0-p2", "ahead_s": 8})["ok"] is False
    r = on.valve({"line": "r5-0-p2", "ahead_s": 30})
    assert r["ok"] and r["ahead_s"] == 10.0                                  # never past lead_cap_s


def _drawn_ahead(hub):
    n = 0
    while n < 40:
        job = hub.next_job()
        if job is None or job.get("prime") or job.get("line") != "r5-0-p2":
            break
        hub.store(job["line"], job["ci"], [b"x"] * 28, 0.9, sound=job.get("sound"))
        n += 1
    return n


def test_service_draws_a_held_piece_ahead_through_the_hold(monkeypatch):
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    monkeypatch.setattr(FS, "encode_jpeg", lambda p, q: b"x", raising=False)
    base = _drawn_ahead(_hub(True))
    hub = _hub(True)
    hub.valve({"line": "r5-0-p2", "ahead_s": 8.0})
    more = _drawn_ahead(hub)
    assert more > base and more * 28 / 25.0 >= 8.0
    assert _drawn_ahead(_hub(False)) == base                                 # off: as today


# ---- the player's half ---------------------------------------------------------------------------------------------------

def _pworld(monkeypatch, whole=False):
    _w = importlib.util.spec_from_file_location("stall_play_world_rv", ROOT / "tests" / "test_stall_play_20261129.py")
    W = importlib.util.module_from_spec(_w)
    _w.loader.exec_module(W)
    if whole:
        monkeypatch.setattr(W, "DESK", dict(W.DESK, **{"v2-stall-smile": dict(W.DESK["v2-stall-smile"], whole=True)}))
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_PLAY",
              "HOUSE_SPEAK_INREPLY_SILENT_FILL", "HOUSE_RELIEF_VALVE"):
        monkeypatch.delenv(k, raising=False)
    st, ph, clock, _ = W._world(roles={"stall": list(W.STALLS)})
    return W, st, ph, clock


HOLD = "v2-stall-smile"                     # the stand-in for v2-pause-hold in the player's test world (80 frames, 3.33 s)


def test_player_plays_the_planned_hold_repeated(monkeypatch):
    W, st, ph, clock = _pworld(monkeypatch)
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    out = st.ask(ph, 8.9, "r1-2-p5", W.ANCHORS, chain={"hold": "r1-2-p5", "avoid": [], "n": 1, "context": "paused",
                                                         "rung": "long", "valve": {"key": HOLD, "hold_s": 8.9}})
    assert out["played"] == HOLD and out["valve"] == {"planned": True, "reps": 3, "clip_s": pytest.approx(80 / 24.0, abs=1e-3)}
    assert out["lands_at"] == pytest.approx(clock() + W.FADE + 3 * 80 / 24.0, abs=0.01)


def test_player_a_planned_hold_is_not_refused_by_the_gap_and_is_never_whole(monkeypatch):
    W, st, ph, clock = _pworld(monkeypatch, whole=True)
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    st.last_end_at = clock() - 1.0                                      # a stall ended 1 s ago (the gap is 8 s)
    out = st.ask(ph, 4.0, "r1-2-p6", W.ANCHORS, chain={"hold": "r1-2-p6", "avoid": [], "valve": {"key": HOLD,
                                                                                                    "hold_s": 4.0}})
    assert out["played"] == HOLD and "whole" not in out
    clock.t += W.FADE
    ph.cam_done()
    st.tick(ph)
    land = st.land(ph, 0, at=clock() + 0.6, line="r1-2-p6", anchors=W.ANCHORS)
    assert not land.get("whole") and land["lands_at"] is not None       # left at the exact time, not at its end


def test_player_off_the_valve_part_is_ignored(monkeypatch):
    """The valve switch off: a chain's valve part changes nothing (the same answer as the same ask without it)."""
    ch = {"hold": "r1-2-p5", "avoid": []}
    for inreply in ("", "1"):
        got = []
        for valve in (None, {"key": HOLD, "hold_s": 8.9}):
            W, st, ph, clock = _pworld(monkeypatch)
            if inreply:
                monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
            c = dict(ch, **({"valve": valve} if valve else {}))
            out = st.ask(ph, 8.9, "r1-2-p5", W.ANCHORS, chain=c)
            assert "valve" not in out
            got.append((out.get("played"), out.get("lands_at")))
        assert got[0] == got[1], (inreply, got)


# ---- the bridge's paragraph cut --------------------------------------------------------------------------------------------

def _bridge():
    sys.path.insert(0, str(ROOT / "modules" / "ear"))
    from crissa_bridge import ear_bridge  # noqa: PLC0415
    return ear_bridge


def test_paragraph_cut_only_fires_under_load_never_when_quiet(monkeypatch, tmp_path):
    """The User 2026-12-09: paragraph cut is a runtime catch-up fallback under load ONLY, never a rule when quiet."""
    eb = _bridge()
    p1 = ("In the beginning God created the heaven and the earth. " * 3).strip()   # 167 chars (> PARA_CUT_MIN=120, <= 200)
    p2 = ("And the earth was without form, and void. " * 12).strip()
    text = p1 + "\n\n" + p2
    monkeypatch.setattr(eb, "HOME", tmp_path)
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_SHARE", raising=False)
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_PARAGRAPH_CUT", raising=False)
    off, _ = eb.next_reading_piece(text, 0, target=760, chunk=760, done=True)
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_PARAGRAPH_CUT", "1")
    # Quiet (not under load): does NOT cut at paragraph end; reads straight through
    quiet_on, _ = eb.next_reading_piece(text, 0, target=760, chunk=760, done=True)
    assert quiet_on == off and "And the earth" in quiet_on
    # Under load: cuts cleanly at the paragraph end so the valve can catch up
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    (tmp_path / "logs").mkdir(exist_ok=True)
    (tmp_path / "logs" / "relief-valve-load.json").write_text(json.dumps({"t": 1000.0, "loaded": True, "until": 1100.0}))
    monkeypatch.setattr(eb.time, "time", lambda: 1050.0)
    loaded_on, npos = eb.next_reading_piece(text, 0, target=760, chunk=760, done=True)
    assert loaded_on == p1
    nxt, _ = eb.next_reading_piece(text, npos, target=760, chunk=760, done=True)
    assert nxt.startswith("And the earth")


def test_paragraph_cut_a_long_sentence_at_its_comma(monkeypatch):
    eb = _bridge()
    long = "and " + ", and ".join("the waters under the firmament were gathered" for _ in range(30)) + "."
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_PARAGRAPH_CUT", "1")
    on, _ = eb.next_reading_piece(long, 0, target=760, chunk=760, done=True)
    assert on.endswith(",")
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_PARAGRAPH_CUT")
    off, _ = eb.next_reading_piece(long, 0, target=760, chunk=760, done=True)
    assert not off.endswith(",")


def test_paragraph_cut_keeps_a_short_paragraph_with_the_next(monkeypatch):
    eb = _bridge()
    text = "Chapter 2\n\n" + ("Thus the heavens and the earth were finished. " * 8).strip()
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_PARAGRAPH_CUT", "1")
    on, _ = eb.next_reading_piece(text, 0, target=760, chunk=760, done=True)
    assert on.startswith("Chapter 2") and "Thus" in on


def test_the_known_text_record_only_with_the_valve(monkeypatch, tmp_path):
    eb = _bridge()
    p = tmp_path / "k.json"
    monkeypatch.delenv("HOUSE_RELIEF_VALVE", raising=False)
    assert eb.valve_known_note("text", "T", path=p) is False and not p.exists()
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    monkeypatch.setattr(eb, "_log", lambda *a, **k: None)
    assert eb.valve_known_note("Lead.\n\nThe text.", "Genesis 1", path=p) is True
    rec = json.loads(p.read_text())
    assert rec["known"] is True and rec["turn"].startswith("r") and rec["text"] == "Lead.\n\nThe text."


def test_ladder_rung2_takes_pause_short_on_its_own(monkeypatch):
    """95's ruling 12-05: the silent-fill ladder's rung 2 takes the library's pause_short clip (v2-pause-hold) on its own,
    not only when that clip is also in the fill pool (a hold at the anchor is not a flourish)."""
    W, st, ph, clock = _pworld(monkeypatch)
    W.DESK["v2-pause-hold"] = W._row("pause", speech=False)            # in the library, on her hub, not a flourish
    st, ph, clock, _ = W._world(roles={"stall": list(W.STALLS), "pause_short": ["v2-pause-hold"]})
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    out = st.ask(ph, 2.4, "r1-2-p5", W.ANCHORS, chain={"hold": "r1-2-p5", "avoid": [], "n": 1, "context": "paused",
                                                         "rung": "short"})
    assert out["played"] == "v2-pause-hold", out


def test_after_a_planned_hold_the_piece_starts_on_the_glass_within_3_frames(monkeypatch, tmp_path):
    """28's finding (share RESULT-20261205-eyes-3b-card-run.md iv): a piece's start is predicted when it arrives and knows
    no hold. The valve's hold is left by the LAND op: the glass is faded onto the frame the piece was drawn from (its
    start_frame on the plate), timed to the piece's first picture; so after a hold of N s the piece starts within 3 frames
    of the glass whatever N is."""
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BUYS_MIN_S", "0")            # the hold / clip mechanics: no worth gate
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    _known(tmp_path)
    w = World(monkeypatch)
    w.start_frame = 37                                                  # the frame predicted at its arrival
    w.wait()
    held = hs._LINE["relief_valve"]["hold_s"]
    assert held > 4.0                                                   # a real hold of N s
    lands = [c for c in w.calls if c[0] == "stall" and c[1] == "land"]
    assert len(lands) == 1
    body = lands[0][2]
    assert body["loop_frame"] == 37                                     # the glass goes to the drawing's own frame
    landed = max(lands[0][3] + 0.5, float(body["at"]))                 # the glass shows frame 37 from here on
    first_picture = w.t + hs._speak_offset_s()                          # the piece's t0: her sound was released at w.t
    assert abs(first_picture - landed) * 24.0 <= 3.0, (first_picture - landed)



# ---- (C) his 3-minute rule: no stall that cannot buy the piece its drawn face (his live load test 17:23-17:27) ----------
# His tiles-bench line 17:26:00 (~/.crissa/logs/tiles-bench.jsonl, read only): r6534-0-p7 (732 characters, 41.76 s of
# speech) waited 20.6 s through two clips (v2-pause-fist + v2-stall-sip, rung 3, fallback null) with 0.00 s in hand before
# AND after: the card drew at 1.43-1.51 s a second. His rule (memory human-beats-instead-of-fallback-20261129): "if stall
# buys > 3min then run else run&revert to tiles".
R_LOADED, P7_S = 1.47, 41.76


def test_his_1726_wait_goes_to_the_tiles_with_no_stall_lib():
    d = rv.decide(_pts((0, "period"), (P7_S, "period")), 0.0, R_LOADED, known=False, floor=FLOOR, cap_bank_s=9.44,
                  piece_s=P7_S)
    assert d["act"] == "tiles" and d["at"] == "period" and d["how"] == "reacted"
    assert d["carry_s"] == pytest.approx(7.2 / (1 - 1 / R_LOADED), abs=0.05) and d["carry_s"] < P7_S
    assert "3-minute" in d["why"] and rv.log_fields(d)["tiles"] is True


def test_a_bank_that_carries_the_piece_is_still_judged_by_the_worth_of_the_pause():
    d = rv._decide(_pts((0, "period"), (P7_S, "period")), 0.0, R512_FULL, known=False, floor=FLOOR, cap_bank_s=9.44,
                   piece_s=P7_S)
    assert d["act"] == "clip"                                            # 110 s carried: the carry rule lets it through
    d = rv.decide(_pts((0, "period"), (P7_S, "period")), 0.0, R512_FULL, known=False, floor=FLOOR, cap_bank_s=9.44,
                  piece_s=P7_S)
    assert d["act"] == "tiles" and d["rule"] == "buys" and d["was"] == "clip"   # 5.3 s for 41.8 s: 7.9 per s, under 16.8
    assert rv.decide(_pts((0, "period")), 30.0, R_LOADED, known=False, floor=FLOOR, piece_s=P7_S)["act"] == "none"


def test_his_1726_wait_no_clip_and_her_sound_at_once(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    w = World(monkeypatch, rho=R_LOADED, quiet=0.84, recent=[1.43, 1.47, 1.51, 1.49], start_bank=0.0)
    w.wait(cap_s=3.0)
    assert w.asks() == [] and not [c for c in w.calls if c[0] == "stall" and c[1] in ("ask", "plan", "play")]
    assert ("/line/valve" in [p[0] for p in w.posts]) and w.posts[0][1].get("tiles")
    assert w.t - w.t0 < 0.2                                              # no 20.6 s wait: the tiles paint it from its start
    v = hs._LINE["relief_valve"]
    assert v["act"] == "tiles" and v["carry_s"] < v["piece_s"]
    row = json.loads((tmp_path / "logs" / "tiles-bench.jsonl").read_text().splitlines()[-1])
    assert row["by"] == "valve" and row["tiles"] is True and row["fallback"] == "tiles" and row["clips"] == []
    assert row["how"] == "reacted" and row["at"] in ("period", "comma", "paragraph", "anywhere") and "3-minute" in row["why"]


def test_the_card_free_again_the_drawn_head_is_tried_again(monkeypatch):
    """A line left to the tiles draws nothing: the service's recent rates go stale after 20 s, the forecast is the quiet
    rate again."""
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    hub = _hub(True)
    hub.draw_s, hub.draw_at = [1.65, 1.66, 1.69, 1.67], 1000.0
    assert hub.line_state("r5-0-p2")["valve"]["recent_rho"]
    hub.clock.t = 1021.0
    assert hub.line_state("r5-0-p2")["valve"]["recent_rho"] == []


def test_service_declines_a_piece_the_valve_leaves_to_the_tiles(monkeypatch):
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    hub = _hub(True)
    r = hub.valve({"line": "r5-0-p2", "tiles": "his 3-minute rule"})
    assert r["ok"] and "relief valve" in r["declined"]
    assert "relief valve" in hub.line_state("r5-0-p2").get("declined", "")
    assert _hub(False).valve({"line": "r5-0-p2", "tiles": "x"})["ok"] is False


# ---- THE REDRAW-LATE HOLD (HOUSE_STALL_FOLLOW_GLASS_HOLD; his p7 record under load, 17:26) ---------------------------------
# ~/.crissa/logs/house-speak-lines.jsonl, r6534-0-p7 (read only): follow_glass_kept "the redraw (7.41 s) would end 3.94 s
# past the landing (> 0.0 s): the start stays"; the land then went to loop frame 212 (stall_land), the wrong start after
# the drink. The fill clip's road asks with late_s 0.0.
P7_KEPT = "the redraw (7.41 s) would end 3.94 s past the landing (> 0.0 s): the start stays"


class _P7:
    def __init__(self, monkeypatch, n_late=3.94, now=T0):
        self.t = now
        self.recues, self.posts = [], []
        self.prep = types.SimpleNamespace(line="r6534-0-p7", hold_n=4, hold_per_s=7.41 / 6, start_frame=212)
        self.prep.recue = lambda body: self.recues.append(json.loads(json.dumps(body))) or {
            "recued": True, "redrawn": 6, "anchor": "ro000", "frame": 0}
        redraw = 6 * (7.41 / 6)
        self.lands = now + redraw + hs._speak_offset_s() - n_late
        monkeypatch.setattr(hs, "_stall_post", lambda body: self.posts.append((round(self.t, 3), dict(body))) or (
            {"ok": True, "played": "v2-pause-hold", "lands_at": self.lands + 4.6} if body.get("chain")
            else {"ok": True, "lands_at": float(body.get("at") or 0)}))

    def follow(self):
        return hs._follow_glass(self.prep, self.lands, None, lambda: self.t, "a fill clip runs to its anchor (v2-stall-sip)",
                                late_s=0.0, said=True)


def test_p7_off_twin_keeps_the_wrong_start_as_his_log(monkeypatch):
    monkeypatch.delenv("HOUSE_STALL_FOLLOW_GLASS_HOLD", raising=False)
    w = _P7(monkeypatch)
    assert w.follow() is False
    assert hs._LINE["follow_glass_kept"] == P7_KEPT and not w.recues and w.prep.start_frame == 212
    assert not hasattr(w.prep, "_redraw_hold")


def test_p7_the_hold_buys_the_394_s_and_the_piece_starts_on_frame_0(monkeypatch):
    monkeypatch.setenv("HOUSE_STALL_FOLLOW_GLASS_HOLD", "1")
    w = _P7(monkeypatch)
    assert w.follow() is True and "follow_glass_kept" not in hs._LINE
    aim = w.lands + 3.94
    (rc,) = w.recues
    assert rc["loop_clock"]["frame"] == 0 and rc["loop_clock"]["at"] == pytest.approx(aim, abs=0.01)
    assert rc["expected_t0"] == pytest.approx(aim, abs=0.01) and rc["redraw"] and rc["whole_land"]
    assert w.prep.start_frame == 0                                       # not 212: the right frame
    assert w.prep._redraw_hold["hold_s"] == pytest.approx(3.94, abs=0.01)
    hs._redraw_hold_tick(w.prep, lambda: w.t)                             # before the clip lands: nothing yet
    assert not w.posts
    w.t = w.lands
    hs._redraw_hold_tick(w.prep, lambda: w.t)
    ask, land = w.posts
    v = ask[1]["chain"]["valve"]
    assert v["key"] == "v2-pause-hold" and v["hold_s"] == pytest.approx(3.94, abs=0.01) and v["long"] == "repeat"
    assert land[1]["op"] == "land" and land[1]["loop_frame"] == 0 and land[1]["at"] == pytest.approx(aim, abs=0.01)
    hs._redraw_hold_tick(w.prep, lambda: w.t + 1)                         # once
    assert len(w.posts) == 2
    assert hs._LINE["follow_glass"]["hold"]["played"] == "v2-pause-hold"


def test_p7_over_the_cap_keeps_the_start_and_leaves_it_to_the_tiles_rule(monkeypatch):
    monkeypatch.setenv("HOUSE_STALL_FOLLOW_GLASS_HOLD", "1")
    w = _P7(monkeypatch, n_late=5.2)
    assert w.follow() is False and "the start stays" in hs._LINE["follow_glass_kept"] and not w.recues
    monkeypatch.setenv("HOUSE_STALL_FOLLOW_GLASS_HOLD_MAX_S", "6")
    hs._LINE.clear()
    w = _P7(monkeypatch, n_late=5.2)
    assert w.follow() is True


def test_player_takes_the_redraw_hold_with_its_own_switch(monkeypatch):
    W, st, ph, clock = _pworld(monkeypatch)
    monkeypatch.setenv("HOUSE_STALL_FOLLOW_GLASS_HOLD", "1")                 # the valve itself off
    out = st.ask(ph, 3.94, "r6534-0-p7", W.ANCHORS, chain={"hold": "r6534-0-p7", "avoid": [], "rung": "redraw_hold",
                                                            "valve": {"key": HOLD, "hold_s": 3.94, "long": "repeat"}})
    assert out["played"] == HOLD and out["valve"]["planned"] is True and out["valve"]["reps"] == 2


# ---- THE WORTH OF A PAUSE (95's ruling 12-05 evening: the 3-minute rule's scope, for EVERY valve pause) ---------------------
# h = the pause, S = the drawn speech it buys (the stretch it was sized for, or what the bank it reaches carries, whichever is
# less). h < 1.5 s: her loop, no clip; else S / h >= BUYS_MIN_S / MAX_S (180 / 10.7 = 16.8); else the tiles paint the piece.

def test_worth_a_15_s_piece_at_1_47_with_3_s_in_hand_goes_to_the_tiles():
    for known in (False, True):                                          # reacted (a clip) and predicted (the hold) alike
        d = rv.decide(_pts((0, "period"), (15, "period")), 3.0, R_LOADED, known=known, floor=FLOOR, piece_s=15.0)
        assert d["act"] == "tiles" and d["rule"] == "buys" and d["was"] == ("hold" if known else "clip")
        assert d["hold_s"] == pytest.approx(5.93, abs=0.01) and d["buys_s"] == pytest.approx(15.0)
        assert d["buys_ratio"] == pytest.approx(2.53, abs=0.01) and d["buys_min_ratio"] == pytest.approx(180 / 10.7, abs=1e-3)
        f = rv.log_fields(d)
        assert f["tiles"] is True and f["hold_s"] and f["buys_s"] and f["buys_ratio"] and f["rule"] == "buys"


def test_worth_the_40_s_pieces_of_a_known_text_at_1_2_go_to_the_tiles():
    d = rv.decide(_pts((0, "paragraph"), (40, "paragraph")), FLOOR, 1.2, known=True, para_s=40.0, floor=FLOOR, piece_s=40.0)
    assert d["act"] == "tiles" and d["was"] == "hold" and d["hold_s"] == pytest.approx(8.0, abs=0.01)   # 8 s every 40 s: no


def test_worth_a_psalm_at_1_03_keeps_its_hold():
    d = rv.decide(_pts((0, "paragraph"), (90, "paragraph")), FLOOR, 1.03, known=True, para_s=90.0, floor=FLOOR, piece_s=90.0)
    assert d["act"] == "hold" and d["rule"] == "buys" and d["hold_s"] == pytest.approx(2.7, abs=0.01)   # 2.7 s for 90 s
    assert d["buys_ratio"] >= d["buys_min_ratio"]


def test_worth_a_short_shortfall_on_a_last_short_piece_is_her_loop_never_the_tiles():
    d = rv.decide(_pts((0, "period"), (1.7, "period")), FLOOR, R_LOADED, known=False, floor=FLOOR, piece_s=1.7)
    assert d["act"] == "loop" and d["was"] == "clip" and d["hold_s"] == pytest.approx(0.8, abs=0.01)
    assert rv.loop_max_s({}) == 1.5 and rv.loop_max_s({"HOUSE_SPEAK_PAUSE_RUNG1_S": "1.0"}) == 1.0   # the ladder's own dial


def test_worth_genesis_1_at_1_07_goes_to_the_tiles_unless_he_lowers_the_dial():
    S = 3866 / 16.5
    args = (_pts((0, "paragraph"), (S, "paragraph")), 1.12, R512_FULL)
    kw = dict(known=True, para_s=S, floor=FLOOR, cap_bank_s=9.44, piece_s=40.0)
    assert rv.decide(*args, **kw)["act"] == "tiles"
    assert rv.decide(*args, **kw, env={"HOUSE_RELIEF_VALVE_BUYS_MIN_S": "120"})["act"] == "hold"


def test_worth_the_loop_asks_no_clip_and_no_land(monkeypatch, tmp_path):
    """A valve pause under 1.5 s: house-speak asks the player for nothing; her loop runs on until the bank is back."""
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    w = World(monkeypatch)
    w.prep._valve = {"act": "loop", "was": "clip", "at": "period", "how": "reacted", "hold_s": 0.8, "rho": R_LOADED,
                     "target_bank_s": 2.78, "rule": "loop", "why": "a 0.80 s pause (under 1.5 s): her loop, no clip"}
    assert hs._valve_tick(w.prep, w.t0, 2.24, lambda: w.t) is True
    assert not [c for c in w.calls if c[0] == "stall"]                    # no clip, no hold, nothing asked of the player
    assert w.prep._fill["valve"]["act"] == "loop" and w.prep._stall_asked is True
    note = hs._inreply_release(w.prep, lambda: w.t, w.tick)
    assert "loop" in note and not getattr(w.prep, "_stall_land", None)   # no land op: she never left her loop


# ---- RULING 2: the drawn head is retried when the card is free (HOUSE_FLASHHEAD_VALVE_BRAIN) --------------------------------
# Today the recent rates expire 20 s after a draw whatever the card is doing, so under a steady outside load every second
# piece is tried drawn on the quiet rate and let go mid-line. Now (valve_brain): the last measured rates stand while her
# brain's load page shows requests and for 20 s after it goes quiet; after 120 s with nothing drawn, one retry anyway. The
# page is read ONLY while a line is on the air or queued.

class _Load:
    def __init__(self, n=1):
        self.n, self.reads = n, 0

    def __call__(self):
        self.reads += 1
        return {"loads": [{"num_running_reqs": self.n, "num_waiting_reqs": 0}]}


def _vb_hub(on=True, load=None):
    hub = FS.Hub(25.0, 28, 512, None, dict(FS.DEFAULTS, queued_ahead=True, relief_valve=True, valve_brain=on),
                 clock=Clock(1000.0))
    hub.ready = True
    hub._valve_fetch = load
    a = np.full(24000 * 60, 3000, "<i2")
    hub.feed({"line": "r5-0-p2", "unscheduled": True, "sr": 24000,
              "rows": [[0.0, base64.b64encode(a.tobytes()).decode("ascii")]]})
    hub.draw_s, hub.draw_at = [1.65, 1.66, 1.69, 1.67], 1000.0          # the card under load: ~1.48 s a second
    return hub


def _piece_at(hub, t):
    """The valve's one decision for a 15 s piece of a known text with 4 s in hand, at clock t."""
    hub.clock.t = t
    hub.line_state("r5-0-p2")                                            # house-speak asks at the piece's open
    if getattr(hub, "valve_brain", False):
        hub._valve_brain_poll_once()
    v = hub.line_state("r5-0-p2")["valve"]
    rho, _ = rv.forecast_rho(v["rho_quiet"], v["recent_rho"])
    return rv.decide(_pts((0, "period"), (15, "period")), 4.0, rho, known=True, floor=FLOOR, piece_s=15.0)["act"]


def test_ruling2_three_pieces_under_a_held_load_are_tiles_tiles_tiles(monkeypatch):
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    hub = _vb_hub(load=_Load(1))
    assert [_piece_at(hub, t) for t in (1025.0, 1050.0, 1075.0)] == ["tiles", "tiles", "tiles"]


def test_ruling2_load_off_the_drawn_head_again_at_the_next_piece_after_20_s(monkeypatch):
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    load = _Load(1)
    hub = _vb_hub(load=load)
    assert _piece_at(hub, 1025.0) == "tiles"
    hub.clock.t = 1029.75                                                # the poll's last round with her brain writing
    hub.line_state("r5-0-p2")
    assert hub._valve_brain_poll_once()
    load.n = 0                                                           # her brain goes quiet at 1030
    assert _piece_at(hub, 1030.0) == "tiles"
    assert _piece_at(hub, 1049.0) == "tiles"                             # 19.25 s after the last request seen: still stands
    assert _piece_at(hub, 1051.0) == "none"                              # 21.25 s: the quiet rate, the drawn head again


def test_ruling2_the_120_s_safety_retry_under_a_load_that_never_ends(monkeypatch):
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    hub = _vb_hub(load=_Load(1))
    assert _piece_at(hub, 1119.0) == "tiles"
    assert _piece_at(hub, 1121.0) == "none"                              # 120 s with nothing drawn: one retry anyway
    hub.draw_s, hub.draw_at = [1.66, 1.67, 1.68, 1.66], 1122.0            # the retry drew slowly again
    assert _piece_at(hub, 1150.0) == "tiles"


def test_ruling2_off_twin_the_rates_expire_at_20_s_and_no_brain_fields(monkeypatch):
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    load = _Load(1)
    hub = _vb_hub(on=False, load=load)
    assert _piece_at(hub, 1015.0) == "tiles" and _piece_at(hub, 1025.0) == "none"   # today: the quiet rate at 20 s
    v = hub.line_state("r5-0-p2")["valve"]
    assert not any(k.startswith("brain_") for k in v) and load.reads == 0


def test_ruling2_h1b_and_the_light_head_do_not_read_the_valve_poll(monkeypatch):
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    hub = _vb_hub(load=_Load(3))
    _piece_at(hub, 1025.0)
    v = hub.line_state("r5-0-p2")["valve"]
    assert v["brain_reqs"] == 3 and v["brain_polls"] >= 1 and v["brain_quiet_s"] == 0.0
    assert hub._brain_writing() is None and v["writing"] is None         # H1b stays dark
    assert hub._brain_n == 0                                             # the light head's own poll state is untouched


def test_ruling2_idle_means_no_poll_at_all(monkeypatch):
    """THE FIGURE: the scheduler may sleep. 2,400 poll rounds (10 min at 0.25 s) with no line = 0 reads of the load page;
    a line on the air = a read each round; the line over = 0 again."""
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    load = _Load(1)
    hub = FS.Hub(25.0, 28, 512, None, dict(FS.DEFAULTS, queued_ahead=True, relief_valve=True, valve_brain=True),
                 clock=Clock(1000.0))
    hub.ready = True
    hub._valve_fetch = load
    for _ in range(2400):
        hub.clock.t += 0.25
        hub._valve_brain_poll_once()
    assert load.reads == 0 and hub._vb["polls"] == 0
    a = np.full(24000 * 5, 3000, "<i2")
    hub.feed({"line": "r6-0-p1", "unscheduled": True, "sr": 24000,
              "rows": [[0.0, base64.b64encode(a.tobytes()).decode("ascii")]]})
    for _ in range(8):
        hub.clock.t += 0.25
        hub._valve_brain_poll_once()
    assert load.reads == 8
    hub.next = None                                                      # the line is over: nothing queued, its sound ended
    if hub.sound is not None:
        hub.sound.ended = True
    hub.clock.t += 120.0
    for _ in range(2400):
        hub.clock.t += 0.25
        hub._valve_brain_poll_once()
    assert load.reads == 8


def test_ruling2_idle_the_real_poll_thread_reads_nothing(monkeypatch):
    """The service's own thread, pointed at a FAKE load page (no network): idle for 1 s at a 0.05 s poll = 0 reads."""
    import time as _t
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    load = _Load(1)
    cfg = dict(FS.DEFAULTS, queued_ahead=True, relief_valve=True, valve_brain=True, busy_url="http://127.0.0.1:9/fake",
               busy_poll_s=0.05)
    hub = FS.Hub(25.0, 28, 512, None, cfg)
    hub._valve_fetch = load
    _t.sleep(1.0)
    assert load.reads == 0 and hub._vb["polls"] == 0
    # (E3 fault 1) a DEAD thread reads nothing too: that is why this test passed while his live thread had died at its
    # first sleep. The proof that it reads nothing because she is idle: the same thread reads once a line is on the air.
    a = np.full(24000 * 5, 3000, "<i2")
    hub.feed({"line": "r7-0-p1", "unscheduled": True, "sr": 24000,
              "rows": [[0.0, base64.b64encode(a.tobytes()).decode("ascii")]]})
    _t.sleep(0.6)
    assert load.reads >= 3


def test_worth_its_own_switch_line_turns_it_off():
    args = (_pts((0, "period"), (15, "period")), 3.0, R_LOADED)
    kw = dict(known=False, floor=FLOOR, piece_s=15.0)
    assert rv.decide(*args, **kw)["act"] == "tiles"
    assert rv.decide(*args, **kw, env={"HOUSE_RELIEF_VALVE_WORTH": "0"}) == rv._decide(*args, **kw)



# ---- E3 (the foreman 12-05 20:1x, two faults found on his live service after window E2) ---------------------------------------

def test_e3_fault1_the_poll_thread_lives_when_built_as_the_service_builds_it(monkeypatch, tmp_path):
    """His flashhead.log at start: 'Exception in thread valve-brain ... time.sleep(self.busy_poll_s) AttributeError'. Built
    the way main() builds it (load_config from a config file and the unit's environment, Hub(fps, slice_len, size, box,
    cfg, anchors=...)), the thread must be ALIVE after a second, and read the page once a line is on the air."""
    import threading as _th
    import time as _t
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    (tmp_path / "service.json").write_text(json.dumps({"size": 512, "busy_reqs": 0, "light_fallback": True}))
    env = {"HOUSE_RELIEF_VALVE": "1", "HOUSE_FLASHHEAD_VALVE_BRAIN": "1",
           "HOUSE_FLASHHEAD_BUSY_URL": "http://127.0.0.1:9/v1/loads"}       # a dead address: no network in a test
    cfg = FS.load_config(str(tmp_path / "service.json"), env=env)
    before = set(_th.enumerate())
    hub = FS.Hub(25.0, 28, int(cfg["size"]), None, cfg, anchors=[])
    load = _Load(1)
    hub._valve_fetch = load
    _t.sleep(1.0)
    mine = [t for t in set(_th.enumerate()) - before if t.name == "valve-brain"]
    assert len(mine) == 1 and mine[0].is_alive()
    a = np.full(24000 * 5, 3000, "<i2")
    hub.feed({"line": "r8-0-p1", "unscheduled": True, "sr": 24000,
              "rows": [[0.0, base64.b64encode(a.tobytes()).decode("ascii")]]})
    _t.sleep(0.8)
    assert load.reads >= 2 and hub._vb["polls"] >= 2 and mine[0].is_alive()


# His settings (read only, 12-05 20:1x): ~/.crissa/flashhead/service.json and the crissa-flashhead drop-ins.
HIS_SERVICE = {"busy_reqs": 0, "busy_until_heard": True, "decoder_start": "full", "light_fallback": True,
               "light_head_ahead_s": 1.6, "light_head_chunks": 2, "size": 512, "tiny_lead_in_full": 3}
HIS_FH_ENV = {"HOUSE_FLASHHEAD_AHEAD_GUARD": "1", "HOUSE_FLASHHEAD_DECODER_SYNC": "1", "HOUSE_FLASHHEAD_LIGHT_LOSING": "1",
              "HOUSE_FLASHHEAD_PRIME_IDLE_ONLY": "1", "HOUSE_FLASHHEAD_REPLY_LIGHT": "1",
              "HOUSE_FLASHHEAD_REPLY_LIGHT_HEARD": "1", "HOUSE_FLASHHEAD_SIZED_HOLD_QUIET": "1",
              "HOUSE_FLASHHEAD_TTL_AFTER_SOUND": "1", "HOUSE_FLASHHEAD_VALVE_BRAIN": "1", "HOUSE_RELIEF_VALVE": "1",
              "HOUSE_FLASHHEAD_BUSY_URL": "http://127.0.0.1:9/v1/loads",    # (his is :8000; a dead address in a test)
              "HOUSE_FLASHHEAD_VALVE_HONEST": "0", "HOUSE_FLASHHEAD_FAST_VAE": "0"}                        # (b30 12-19) these E3 fixtures pin the light catch-up forecast of before FULL FIRST; the honest twin: test_valve_honest_20261219


def _his_hub(tmp_path, monkeypatch, draws, decs, **env):
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    (tmp_path / "his-service.json").write_text(json.dumps(HIS_SERVICE))
    cfg = FS.load_config(str(tmp_path / "his-service.json"), env=dict(HIS_FH_ENV, **env))
    hub = FS.Hub(25.0, 28, int(cfg["size"]), None, cfg, clock=Clock(1000.0), anchors=[])
    hub.ready = True
    hub._valve_fetch = _Load(0)                                          # her brain quiet
    a = np.full(24000 * 45, 3000, "<i2")
    hub.feed({"line": "r9-0-p3", "unscheduled": True, "sr": 24000,
              "rows": [[0.0, base64.b64encode(a.tobytes()).decode("ascii")]]})
    hub.draw_s, hub._valve_decs, hub.draw_at = list(draws), list(decs), 999.0
    return hub


# a quiet piece on his Wall: the light head's two chunks (0.88-0.92 s), then the full decoder at its own quiet 1.21-1.22 s
QUIET_DRAWS, QUIET_DECS = [0.90, 0.92, 1.22, 1.21], ["light", "light", "full", "full"]


def _his_act(hub, speech, bank):
    v = hub.line_state("r9-0-p3")["valve"]
    rho, _ = rv.forecast_rho(v["rho_quiet"], v["recent_rho"])
    return rv.decide(_pts((0, "period"), (speech, "period")), bank, rho, known=False, floor=FLOOR, piece_s=float(speech)), v


def test_e3_fault2_his_quiet_40_s_piece_with_3_4_s_in_hand_gets_no_pause(monkeypatch, tmp_path):
    hub = _his_hub(tmp_path, monkeypatch, QUIET_DRAWS, QUIET_DECS)
    d, v = _his_act(hub, 40.0, 3.4)
    assert v["dec"] == "light" and v["dec_now"] == "full"                # the service's own catch-up, not the decoder now
    assert v["rho_quiet"] == pytest.approx(0.96 / 1.12, abs=1e-3)
    assert d["act"] == "none"                                            # E2: a 2.3 s action clip nobody needs
    assert _his_act(hub, 30.0, 3.4)[0]["act"] == "none"                  # E2: a 1.4 s wait on her loop
    assert _his_act(hub, 40.0, 2.4)[0]["act"] == "none"                  # E2: TILES


def test_e3_fault2_a_loaded_card_still_takes_over_the_forecast(monkeypatch, tmp_path):
    hub = _his_hub(tmp_path, monkeypatch, [1.65, 1.66, 1.69, 1.67], ["full"] * 4)
    d, v = _his_act(hub, 40.0, 3.4)
    assert min(v["recent_rho"]) > v["rho_quiet"] * 1.10                  # 1.35 x its own quiet: really slower
    assert d["act"] == "tiles"


def test_e3_fault2_full_only_where_the_service_cannot_go_light(monkeypatch, tmp_path):
    hub = _his_hub(tmp_path, monkeypatch, QUIET_DRAWS, QUIET_DECS, HOUSE_FLASHHEAD_LIGHT_LOSING="0")
    v = hub.line_state("r9-0-p3")["valve"]
    assert v["dec"] == "full" and v["rho_quiet"] == pytest.approx(1.22 / 1.12, abs=1e-3)


def test_e3_fault2_off_twin_is_the_e2_forecast(monkeypatch, tmp_path):
    hub = _his_hub(tmp_path, monkeypatch, QUIET_DRAWS, QUIET_DECS, HOUSE_FLASHHEAD_VALVE_CATCHUP="0",
                   HOUSE_FLASHHEAD_VALVE_MARGIN="0")      # (E4's margin is its own switch)
    d, v = _his_act(hub, 40.0, 3.4)
    assert v["dec"] == "full" and "dec_now" not in v and v["recent_rho"] == [round(x / 1.12, 4) for x in QUIET_DRAWS]
    assert d["act"] == "clip" and d["hold_s"] == pytest.approx(2.31, abs=0.01)      # what E2 does on his Wall today


def test_e3_decoders_and_draw_times_grow_together_on_every_store_path(monkeypatch):
    """The forecast pairs each measured chunk with the decoder that drew it (_valve_decs beside draw_s): the line path
    (store), the next-line path (store_next) and the promoted path (_store_promoted, a next-line chunk finished after its
    line went on the air) must each grow both by one."""
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    hub = FS.Hub(25.0, 28, 512, None, dict(FS.DEFAULTS, queued_ahead=True, prepare_next=True, relief_valve=True),
                 clock=Clock(1000.0))
    hub.ready = True
    jpgs = [b"x"] * 28

    def b64(sec):
        return base64.b64encode(np.full(int(24000 * sec), 3000, "<i2").tobytes()).decode("ascii")

    def grew(n, dec):
        assert len(hub.draw_s) == len(hub._valve_decs) == n and hub._valve_decs[-1] == dec

    hub.feed({"line": "L", "t0": 1000.0, "sr": 24000, "rows": [[1000.0, b64(6.0)]], "anchor": "clause"})
    assert hub.sound is not None and hub.sound.line == "L"
    assert hub.store("L", 0, jpgs, 0.9, sound=hub.sound, dec="light") == 28
    grew(1, "light")                                                     # the line path
    out = hub.feed({"line": "P", "unscheduled": True, "sr": 24000, "rows": [[0.0, b64(8.0)]], "anchor": "rest"})
    assert out.get("next") is True and hub.next is not None and hub.next.line == "P"
    assert hub.store_next("P", 0, jpgs, 1.21, hub.next, None, dec="full") == 28
    grew(2, "full")                                                      # the next-line path
    assert hub.store_next("L", 1, jpgs, 0.95, hub.sound, None, dec="small") == 28
    grew(3, "light")                                                     # the promoted path (self.sound is sound)


def test_e3_no_store_site_grows_draw_times_without_the_decoder():
    """A fourth store site cannot skew the forecast unseen: every line that grows draw_s is followed by _note_dec."""
    src = (ROOT / "scripts" / "flashhead-service.py").read_text(encoding="utf-8").splitlines()
    sites = [i for i, ln in enumerate(src) if "self.draw_s = (self.draw_s +" in ln]
    assert len(sites) == 3
    assert all("self._note_dec(" in src[i + 1] for i in sites)


# ---- E4 (the foreman 12-05 22:xx, arm 2 held): the real numbers of arm-v2-held's p3 and p5 -------------------------------
# p3 / p5 drew their own 8 chunks ahead at 1.43 s (the light decoder, 1.43 / 0.96 x 0.857 = 1.28 per second) while the
# piece before was on the air; p3 (37.0 s) then waited about 21 s for its turn with the page unread, the rates expired
# (loaded_at 23.5 s old, over 20 s) and the forecast fell back to the quiet 0.857: the piece was drawn and thrown to tiles.
P3_OWN = [1.434, 1.433, 1.433, 1.436, 1.438, 1.434, 1.436, 1.434]
BANK = 8 * 28 / 25.0                       # 8 chunks of 1.12 s


def _held_hub(tmp_path, monkeypatch, promoted=True, load=2, **env):
    """p3 as the service holds it at its forecast: promoted (the declined piece before it closed) and not yet on the air
    (unscheduled), its whole sound here (ended), its own 8 chunks drawn and stored; her brain loaded (a fake page)."""
    hub = _his_hub(tmp_path, monkeypatch, P3_OWN, ["light"] * 8, **env)
    s = hub.sound
    s.ended = True
    s.valve_own = [(x, "light") for x in P3_OWN]
    hub._valve_fetch = _Load(load)
    hub._vb["touch"] = hub.clock()
    hub.draw_at = hub.clock()
    return hub


def _wait(hub, secs, step=0.25):
    """The poll thread's loop on the hub's own clock: one poll, then step seconds, for secs seconds."""
    for _ in range(int(secs / step)):
        hub._valve_brain_poll_once()
        hub.clock.t += step


def test_e4_fix1_the_page_is_read_while_a_promoted_piece_waits_to_go_on_the_air(monkeypatch, tmp_path):
    hub = _held_hub(tmp_path, monkeypatch)
    hub._valve_brain_poll_once()
    assert hub._vb["loaded_at"] == hub.clock()                           # read once, loaded
    _wait(hub, 21.0)
    v = hub.line_state("r9-0-p3")["valve"]
    assert v["brain_quiet_s"] < 1.0 and hub._vb["polls"] > 60            # E3: stuck at 1 read, brain_quiet_s 21+ s
    assert v["recent_rho"] and min(v["recent_rho"]) > 1.27               # the measured rate stands: not the quiet 0.857


def test_e4_fix1_the_old_stand_expires_without_the_read_and_the_switch_off_twin_is_e3(monkeypatch, tmp_path):
    hub = _held_hub(tmp_path, monkeypatch, HOUSE_FLASHHEAD_VALVE_HELD="0")
    hub._vb["loaded_at"], hub._vb["polls"] = hub.clock(), 1              # the last read, while the piece was still queued
    _wait(hub, 21.0)
    v = hub.line_state("r9-0-p3")["valve"]
    assert v["recent_rho"] == [] and hub._vb["polls"] == 1               # what arm 2 showed: rates expired, 0.857 used


def test_e4_fix1_idle_still_reads_nothing(monkeypatch, tmp_path):
    hub = _held_hub(tmp_path, monkeypatch)
    s = hub.sound
    s.unscheduled, s.t0 = False, 900.0                                    # a finished line (its sound ended 100 s ago)
    hub.sound = s
    _wait(hub, 5.0)
    assert hub._vb["polls"] == 0 and hub._valve_fetch.reads == 0         # idle proof: nothing on the air, nothing held
    hub.sound = None
    _wait(hub, 2.0)
    assert hub._valve_fetch.reads == 0


def test_e4_fix1_a_held_piece_nobody_asks_about_for_60_s_is_not_read(monkeypatch, tmp_path):
    hub = _held_hub(tmp_path, monkeypatch)
    hub.clock.t += 61.0
    hub._valve_brain_poll_once()
    assert hub._vb["polls"] == 0


def test_e4_fix2_the_forecast_uses_the_pieces_own_chunks_not_the_lines_last_four(monkeypatch, tmp_path):
    hub = _held_hub(tmp_path, monkeypatch, HOUSE_FLASHHEAD_VALVE_MARGIN="0")
    hub.draw_s, hub._valve_decs = [0.9, 0.92, 0.9, 0.9], ["light"] * 4    # the line before it was quiet
    hub._vb["loaded_at"] = hub.clock()
    v = hub.line_state("r9-0-p3")["valve"]
    assert v["recent_rho"] == [round(x / 1.12, 4) for x in P3_OWN[-4:]]  # its own 1.28, not the quiet line's 0.8
    rho, why = rv.forecast_rho(v["rho_quiet"], v["recent_rho"])
    assert rho == pytest.approx(1.28, abs=0.005) and "recent median" in why
    hub2 = _held_hub(tmp_path, monkeypatch, HOUSE_FLASHHEAD_VALVE_MARGIN="0", HOUSE_FLASHHEAD_VALVE_OWN="0")
    hub2.draw_s, hub2._valve_decs = [0.9, 0.92, 0.9, 0.9], ["light"] * 4
    hub2._vb["loaded_at"] = hub2.clock()
    assert max(hub2.line_state("r9-0-p3")["valve"]["recent_rho"]) < 0.9  # the off twin: the line's own last four


def test_e4_fix2_one_chunk_of_its_own_is_not_evidence(monkeypatch, tmp_path):
    hub = _held_hub(tmp_path, monkeypatch, HOUSE_FLASHHEAD_VALVE_MARGIN="0")
    hub.sound.valve_own = [(1.434, "light")]
    hub.draw_s, hub._valve_decs = [0.9, 0.92, 0.9, 0.9], ["light"] * 4
    hub._vb["loaded_at"] = hub.clock()
    assert max(hub.line_state("r9-0-p3")["valve"]["recent_rho"]) < 0.9


def test_e4_fix3_the_margin_p3_fits_p5_does_not(monkeypatch, tmp_path):
    """arm-v2-held: at 1.28 and 8.96 s in hand the bank carries 40.9 s of speech. p3 (37.0 s) fits with 5 % to spare;
    p5 (41.3 s) needs about 0.1 s more: her loop, never a switch inside the piece."""
    hub = _held_hub(tmp_path, monkeypatch)
    v = hub.line_state("r9-0-p3")["valve"]
    rho, _ = rv.forecast_rho(v["rho_quiet"], v["recent_rho"])
    assert rho == pytest.approx(1.2986, abs=0.003)                       # the measured 1.2804 through the 5 % margin
    assert rv.runway(BANK, 37.0 * 1.0, rho) >= 0.0 and rv.runway(BANK, 41.3, rho) < 0.0
    assert rv.runway(BANK, 41.3, 1.2804) > -0.1                          # without the margin p5 is only 0.08 s short
    d3 = rv.decide(_pts((0, "period"), (37.0, "period")), BANK, rho, known=False, floor=0.0, piece_s=37.0)
    d5 = rv.decide(_pts((0, "period"), (41.3, "period")), BANK, rho, known=False, floor=0.0, piece_s=41.3)
    assert d3["act"] == "none" and d5["act"] != "tiles"                  # p5: at most a short wait, not the tiles


def test_e4_fix3_margin_zero_is_the_raw_rate_and_quiet_rates_are_never_marginned(monkeypatch, tmp_path):
    hub = _held_hub(tmp_path, monkeypatch, HOUSE_FLASHHEAD_VALVE_MARGIN="0")
    assert hub.line_state("r9-0-p3")["valve"]["recent_rho"] == [round(x / 1.12, 4) for x in P3_OWN[-4:]]
    hub = _held_hub(tmp_path, monkeypatch)
    assert hub._valve_margin_rate(0.857) == 0.857 and hub._valve_margin_rate(1.0) == 1.0
    assert hub._valve_margin_rate(1.28) == pytest.approx(1.2986, abs=0.0005)
    assert hub._valve_margin_rate(100.0) == 20.0                          # past what any bank carries: a cap, not a sign flip


def test_e4_own_chunks_are_recorded_on_every_store_path(monkeypatch):
    monkeypatch.setattr(FS, "say", lambda *a, **k: None)
    hub = FS.Hub(25.0, 28, 512, None, dict(FS.DEFAULTS, queued_ahead=True, prepare_next=True, relief_valve=True),
                 clock=Clock(1000.0))
    hub.ready = True
    jpgs = [b"x"] * 28

    def b64(sec):
        return base64.b64encode(np.full(int(24000 * sec), 3000, "<i2").tobytes()).decode("ascii")
    hub.feed({"line": "L", "t0": 1000.0, "sr": 24000, "rows": [[1000.0, b64(6.0)]], "anchor": "clause"})
    hub.store("L", 0, jpgs, 0.9, sound=hub.sound, dec="light")
    assert hub.sound.valve_own == [(0.9, "light")]
    hub.feed({"line": "P", "unscheduled": True, "sr": 24000, "rows": [[0.0, b64(8.0)]], "anchor": "rest"})
    hub.store_next("P", 0, jpgs, 1.21, hub.next, None, dec="full")
    assert hub.next.valve_own == [(1.21, "full")]
    hub.store_next("L", 1, jpgs, 0.95, hub.sound, None, dec="small")
    assert hub.sound.valve_own == [(0.9, "light"), (0.95, "light")]
