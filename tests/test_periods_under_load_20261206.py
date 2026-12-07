"""b26 PERIODS UNDER LOAD (the foreman 12-06; design share DESIGN-20261206-periods-under-load.md; ROAD (i)).

His eye (00:06-00:09, a known reading under the load dial): "tiles. Seems like no attempt to catch up" / "she has had
periods to pause though". The live record r29834-0: pieces of 41.6 / 44.2 / 18.4 s went to tiles by the carry and worth
rules at rho 1.35 with an empty bank. NOW, while the valve reads LOAD (the E4 evidence: the piece's recent rates over the
quiet rate by more than 10 %) and the dial HOUSE_RELIEF_VALVE_SHARE is on (repo default 0 = off):
  * the bridge cuts the reading into sentence-sized pieces (200 characters at most, about 12 s), so every open is a period;
  * the valve's one decision at that open is the PLAIN HOLD sized to the PIECE ITSELF (bank needed = floor + S (1 - 1/rho)),
    for every piece, a known text or brain-written (how predicted: the 180 s spacing of reacted pauses never applies);
  * the give-up dial replaces the worth and carry rules: rho - 1 over the dial = the whole piece on tiles;
  * the TRANSITION piece (cut large before the load came: one hold could not bank it) goes WHOLE to tiles, never a hold
    followed by a fall;
  * QUIET is byte for byte today.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "lib"))
from test_relief_valve_20261205 import World, fresh, hs, T0, PARA, rv, _pts, FLOOR  # noqa: E402,F401

RHO = 1.35                                   # tonight's loaded rate (chunks 1.47-1.49 s on the light head)
CAP = 8.84                                   # the service's cap bank less half a chunk, as the foreman's paper run used
GAP = 0.77                                   # the bench's gap between two pieces


@pytest.fixture(autouse=True)
def dial_clean(monkeypatch):
    for k in ("HOUSE_RELIEF_VALVE_SHARE", "HOUSE_RELIEF_VALVE_LOAD_PIECE_CHARS", "HOUSE_RELIEF_VALVE_LOAD_STAND_S"):
        monkeypatch.delenv(k, raising=False)


def _dec(S, bank=0.0, rho=RHO, loaded=True, known=True, **kw):
    pts = _pts((0, "period"), (S, "period"))
    return rv.decide(pts, bank, rho, known=known, para_s=S, cap_bank_s=CAP, piece_s=S, loaded=loaded, **kw)


# ---- the rule in the lib ------------------------------------------------------------------------------------------------

def test_the_live_figures_today_are_tiles(monkeypatch):
    """RED BEFORE: tonight's three pieces, bank 0.0, rho 1.35, dial off = what the record shows (tiles, carry / buys)."""
    d1 = rv.decide(_pts((0, "period"), (41.6, "period")), 0.0, RHO, known=True, para_s=41.6, cap_bank_s=CAP, piece_s=41.6)
    d3 = rv.decide(_pts((0, "period"), (18.4, "period")), 0.0, RHO, known=True, para_s=18.4, cap_bank_s=CAP, piece_s=18.4)
    assert d1["act"] == "tiles" and d1["rule"] == "carry" and d3["act"] == "tiles" and d3["rule"] == "buys"


def test_the_trap_a_sentence_is_held_for_its_own_speech_not_the_floor(monkeypatch):
    """The foreman's finding 2: a 10.0 s piece with no later point must be held for ITS OWN speech, about 6.5 s from an
    empty bank (bank needed 2.24 + 10 x (1 - 1/1.35) = 4.83 s), not 3.0 s (the floor alone, buying nothing)."""
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    d = _dec(10.0)
    need = FLOOR + 10.0 * (1 - 1 / RHO)
    assert d["act"] == "hold" and d["how"] == "predicted" and d["at"] == "period"
    assert d["hold_s"] == pytest.approx(need * RHO, abs=0.01) and d["hold_s"] == pytest.approx(6.52, abs=0.02)
    assert d["target_bank_s"] == pytest.approx(need, abs=0.01) and d["rule"] == "share"
    d2 = _dec(10.0, bank=3.0)                                     # a bank in hand: less
    assert d2["hold_s"] == pytest.approx((need - 3.0) * RHO, abs=0.01)
    assert _dec(10.0, bank=need + 1.0)["act"] == "none"           # in reach: nothing


def test_every_sentence_of_the_live_reading_is_held_and_drawn_the_total_is_about_the_share(monkeypatch):
    """41.6 s of her reading cut into four 10.4 s sentences, bank 0.0 at the first open, rho 1.35, a 0.77 s gap between
    pieces (the service draws through it): every one is a hold, none is tiles, the whole hold is about 0.35 x the speech."""
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    S, n = 10.4, 4
    bank, total = 0.0, 0.0
    for i in range(n):
        d = _dec(S, bank=bank)
        assert d["act"] in ("hold", "none") and d["act"] != "tiles", (i, d)
        h = d.get("hold_s") or 0.0
        total += h
        bank = bank + h / RHO - S * (1 - 1 / RHO)                  # the hold draws, the speech spends
        assert bank >= FLOOR - 0.05                                # never below the floor: no fall
        bank += GAP / RHO                                          # the gap is part of the pause
    assert 0.30 * S * n <= total <= 0.35 * S * n + FLOOR * RHO


def test_over_the_dial_the_whole_piece_goes_to_tiles(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    d = _dec(10.4, rho=1.5)                                        # 0.50 of pause per second of speech: over 0.40
    assert d["act"] == "tiles" and d["rule"] == "share" and d.get("tiles") is None
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.30")
    assert _dec(10.4, rho=RHO)["act"] == "tiles"                   # 0.35 is over a 0.30 dial


def test_the_transition_piece_goes_whole_to_tiles_never_a_hold_then_a_fall(monkeypatch):
    """The load arrives mid-reading: the next piece is already cut large (41.6 s). One hold cannot bank it (needs 13.0 s
    of bank against the 8.84 s the service keeps): the WHOLE piece on tiles, as E4 does today."""
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    for S in (41.6, 44.2, 30.0):
        d = _dec(S)
        assert d["act"] == "tiles", (S, d)
        assert d["rule"] == "whole" and "transition" in d["why"]
    assert _dec(20.0)["act"] == "hold"                             # one hold can bank it: held, not tiles


def test_quiet_is_byte_for_byte_today(monkeypatch):
    """Not loaded (the rate at or under the quiet rate +10 %): the same decision as with the dial off, for any piece."""
    for S in (10.4, 18.4, 41.6, 44.2):
        for rho in (0.86, 1.0, 1.05, 1.07):
            for bank in (0.0, 3.0, 9.0):
                monkeypatch.delenv("HOUSE_RELIEF_VALVE_SHARE", raising=False)
                off = _dec(S, bank=bank, rho=rho, loaded=False)
                monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
                on = _dec(S, bank=bank, rho=rho, loaded=False)
                assert on == off
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_SHARE")
    assert _dec(10.4, loaded=True) == _dec(10.4, loaded=False)      # the dial off: loaded changes nothing either


def test_a_brain_written_piece_gets_the_plain_hold_too(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    d = _dec(10.4, known=False)
    assert d["act"] == "hold" and d["how"] == "predicted"          # never a clip, never "reacted" (no 180 s spacing)


def test_a_hold_under_the_loop_rung_is_her_loop(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    d = _dec(10.4, bank=4.6)
    assert d["act"] == "loop" and d["hold_s"] < 1.5


def test_loaded_now_is_the_forecasts_own_evidence():
    assert rv.loaded_now(0.857, [1.2986, 1.30, 1.31]) is True
    assert rv.loaded_now(0.857, [0.9, 0.88]) is False
    assert rv.loaded_now(0.857, []) is False
    assert rv.loaded_now(1.07, [1.15, 1.16]) is False             # 1.15 is not over 1.07 x 1.10


# ---- house-speak: the open of a sentence-sized piece on the fake clock -----------------------------------------------------

S12 = ("In the beginning God created the heaven and the earth. And the earth was without form, and void; and darkness "
       "was upon the face of the deep.")                            # about 8 s of speech


def _world(monkeypatch, tmp_path, text=S12, **kw):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    kw.setdefault("rho", RHO)
    kw.setdefault("quiet", 0.857)
    kw.setdefault("recent", (1.30, 1.31, 1.32, 1.30))
    kw.setdefault("start_bank", 0.0)
    prev = [{"name": "r96778-1-p4", "pid": 1, "started": T0 - 7.3, "ended": T0 - 0.09}]
    (tmp_path / "logs" / "speak-reply-pieces.json").write_text(json.dumps(prev))
    w = World(monkeypatch, **kw)
    hs._PIECE_TEXT["text"] = text
    return w


def test_a_loaded_open_takes_the_plain_hold_at_the_period(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    w = _world(monkeypatch, tmp_path)
    w.wait(cap_s=3.0)
    v = hs._LINE["relief_valve"]
    assert v["act"] == "hold" and v["how"] == "predicted" and v["at"] == "period"
    asks = w.asks()
    assert len(asks) == 1 and asks[0][2]["chain"]["valve"]["key"] == "v2-pause-hold"      # the hold, no prop, no clip
    assert float(v["hold_s"]) > 1.5


def test_a_brain_written_open_follows_the_same_rule_and_the_spacing_never_applies(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    (tmp_path / "logs").mkdir(exist_ok=True)
    (tmp_path / "logs" / "relief-valve-state.json").write_text(json.dumps({"last_reacted_at": T0 - 5}))
    w = _world(monkeypatch, tmp_path, writing=True)
    w.wait(cap_s=3.0)
    v = hs._LINE["relief_valve"]
    assert v["act"] == "hold" and v["how"] == "predicted" and v.get("skip") is None


def test_over_the_dial_the_open_declines_the_piece_to_tiles(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.30")
    w = _world(monkeypatch, tmp_path)
    w.wait(cap_s=3.0)
    assert [p for p in w.posts if p[0] == "/line/valve" and p[1].get("tiles")] and w.prep.declined
    assert hs._LINE["relief_valve"]["rule"] == "share"


def test_quiet_open_is_unchanged_with_the_dial_on(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    a = _world(monkeypatch, tmp_path, rho=0.86, quiet=0.857, recent=(0.86, 0.87))
    a.wait(cap_s=3.0)
    got_on = (hs._LINE.get("relief_valve"), [c[:4] for c in a.calls], a.posts)
    hs._LINE.clear()
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_SHARE")
    b = _world(monkeypatch, tmp_path, rho=0.86, quiet=0.857, recent=(0.86, 0.87))
    b.wait(cap_s=3.0)
    assert got_on == (hs._LINE.get("relief_valve"), [c[:4] for c in b.calls], b.posts)


def test_the_open_writes_the_load_signal_the_bridge_reads(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    w = _world(monkeypatch, tmp_path)
    w.wait(cap_s=3.0)
    rec = json.loads((tmp_path / "logs" / "relief-valve-load.json").read_text())
    assert rec["loaded"] is True and rec["until"] > rec["t"] + 20.0     # fresh for this piece's own time AND the stand rule
    assert rec["t"] == pytest.approx(T0, abs=1.0)
    hs._LINE.clear()
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_SHARE")
    (tmp_path / "logs" / "relief-valve-load.json").unlink()
    w2 = _world(monkeypatch, tmp_path)
    w2.wait(cap_s=3.0)
    assert not (tmp_path / "logs" / "relief-valve-load.json").exists()   # the dial off: no signal, no file


def test_a_quiet_open_writes_loaded_false(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    w = _world(monkeypatch, tmp_path, rho=0.86, quiet=0.857, recent=(0.86, 0.87))
    w.wait(cap_s=3.0)
    rec = json.loads((tmp_path / "logs" / "relief-valve-load.json").read_text())
    assert rec["loaded"] is False


def test_the_transition_open_is_whole_tiles_in_house_speak(monkeypatch, tmp_path):
    """A 41.6 s piece cut before the load came, the load read at its open: declined whole, no hold."""
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    big = (PARA[:690].rsplit(". ", 1)[0] + ".")
    w = _world(monkeypatch, tmp_path, text=big)
    w.wait(cap_s=3.0)
    assert w.prep.declined and not w.asks()
    v = hs._LINE["relief_valve"]
    assert v["act"] == "tiles" and v["rule"] == "whole"


# ---- the bridge: the cut ----------------------------------------------------------------------------------------------------

def _bridge():
    sys.path.insert(0, str(ROOT / "modules" / "ear"))
    from crissa_bridge import ear_bridge  # noqa: PLC0415
    return ear_bridge


TEXT = " ".join(("In the beginning God created the heaven and the earth." if i % 2 == 0 else
                 "And the earth was without form, and void; and darkness was upon the face of the deep.") for i in range(20))


def _signal(eb, monkeypatch, tmp_path, *, loaded=True, t=1000.0, until=1100.0):
    monkeypatch.setattr(eb, "HOME", tmp_path)
    (tmp_path / "logs").mkdir(exist_ok=True)
    (tmp_path / "logs" / "relief-valve-load.json").write_text(json.dumps({"t": t, "loaded": loaded, "until": until}))


def test_under_load_the_reading_is_cut_into_sentence_sized_pieces(monkeypatch, tmp_path):
    eb = _bridge()
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    _signal(eb, monkeypatch, tmp_path)
    monkeypatch.setattr(eb.time, "time", lambda: 1050.0)
    piece, npos = eb.next_reading_piece(TEXT, 0, target=760, chunk=760, done=True)
    assert 0 < len(piece) <= 200 and piece[-1] in ".!?" and TEXT[npos - 1] in ".!?"
    rest = []
    pos = 0
    while pos < len(TEXT):
        p, pos = eb.next_reading_piece(TEXT, pos, target=760, chunk=760, done=True)
        assert p and len(p) <= 200 and p[-1] in ".!?"
        rest.append(p)
    assert " ".join(rest).replace("  ", " ") == " ".join(TEXT.split())     # nothing skipped, nothing repeated


def test_quiet_and_off_cut_as_today(monkeypatch, tmp_path):
    eb = _bridge()
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_SHARE", raising=False)
    off, _ = eb.next_reading_piece(TEXT, 0, target=760, chunk=760, done=True)
    assert len(off) > 600
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    _signal(eb, monkeypatch, tmp_path, loaded=False)                       # the load ended: back to large
    monkeypatch.setattr(eb.time, "time", lambda: 1050.0)
    assert eb.next_reading_piece(TEXT, 0, target=760, chunk=760, done=True)[0] == off
    (tmp_path / "logs" / "relief-valve-load.json").unlink()                # no signal at all
    assert eb.next_reading_piece(TEXT, 0, target=760, chunk=760, done=True)[0] == off
    _signal(eb, monkeypatch, tmp_path, loaded=True)
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_SHARE")                         # the dial off: the signal is ignored
    assert eb.next_reading_piece(TEXT, 0, target=760, chunk=760, done=True)[0] == off


def test_the_signal_outlives_the_piece_on_tiles_and_the_cut_after_it_still_sees_the_load(monkeypatch, tmp_path):
    """The transition piece (41.6 s) goes whole to tiles: house-speak read the load at its OPEN (t = 1000) and wrote a signal
    good for the piece's own 41.6 s plus the 20 s stand rule. The bridge arms the piece AFTER it while it is on the air
    (known text: as soon as it begins) and, if not armed, cuts it when it ends (t about 1042): both still see the load. After
    the stand rule has run out (about t = 1062) with no new reading the cut is LARGE again; a quiet open writes loaded False
    and the very next cut is LARGE."""
    eb = _bridge()
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    _signal(eb, monkeypatch, tmp_path, t=1000.0, until=1000.0 + 41.6 + 20.0)
    for now, small in ((1001.0, True), (1042.0, True), (1061.0, True), (1063.0, False)):
        monkeypatch.setattr(eb.time, "time", lambda now=now: now)
        got, _ = eb.next_reading_piece(TEXT, 0, target=760, chunk=760, done=True)
        assert (len(got) <= 200) is small, (now, len(got))
    _signal(eb, monkeypatch, tmp_path, loaded=False, t=1070.0, until=1070.0)
    monkeypatch.setattr(eb.time, "time", lambda: 1070.5)
    assert len(eb.next_reading_piece(TEXT, 0, target=760, chunk=760, done=True)[0]) > 600


def test_a_peek_and_the_take_cut_alike_with_the_same_signal(monkeypatch, tmp_path):
    eb = _bridge()
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    _signal(eb, monkeypatch, tmp_path)
    monkeypatch.setattr(eb.time, "time", lambda: 1050.0)
    a = eb.next_reading_piece(TEXT, 0, target=760, chunk=760, done=True)
    b = eb.next_reading_piece(TEXT, 0, target=240, chunk=760, done=True)
    assert a == b


def test_a_long_sentence_under_load_ends_at_a_comma_or_a_word(monkeypatch, tmp_path):
    eb = _bridge()
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_PARAGRAPH_CUT", "1")
    _signal(eb, monkeypatch, tmp_path)
    monkeypatch.setattr(eb.time, "time", lambda: 1050.0)
    long = "and " + ", and ".join("the waters under the firmament were gathered" for _ in range(30)) + "."
    p, _ = eb.next_reading_piece(long, 0, target=760, chunk=760, done=True)
    assert len(p) <= 200 and p.endswith(",")


def test_a_short_answer_is_one_piece_whatever_the_load(monkeypatch, tmp_path):
    """SCOPE: a reply of under one piece is not cut at all (a short brain-written answer); the cut touches only text the
    bridge already reads in pieces (a reading, or a long brain-written answer streamed past 300 characters)."""
    eb = _bridge()
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    _signal(eb, monkeypatch, tmp_path)
    monkeypatch.setattr(eb.time, "time", lambda: 1050.0)
    short = "In the beginning God created the heaven and the earth."
    assert eb.next_reading_piece(short, 0, target=760, chunk=760, done=True)[0] == short


# ==== TRUE-OPEN SIZING (the foreman's bench (a), 12-06: the listener's silence was 0.70 s per second of speech) ==========
# The hold used to be sized at the piece's FIRST POLL, with the bank the service shows then (0.0: the next line is not yet
# "in hand" until the piece before it is promoted), though the service has its first chunks drawn by the sound's end. The
# floor (2.24 s, x rho = 2.9 s of hold) was re-bought at every open. NOW a loaded open waits (at most LOAD_DEFER_S) for the
# line to be in hand and sizes the hold with the bank THEN.

# the arm's 21 small pieces p4..p24 (speech seconds, bench (a) arm-valve-held-pul-pa)
ARM = [7.8, 7.3, 10.1, 9.8, 10.4, 7.0, 7.4, 10.6, 7.8, 4.2, 10.9, 10.3, 8.9, 9.7, 10.8, 10.6, 11.3, 10.4, 4.6, 10.6, 7.7]
RHO_ARM = 1.2967
TRUE_BANK = 2.24            # the service's two chunks once the line is promoted (p5, p9, p13 of the arm, and p8 by its log)


def _gated(w, in_hand_after=0.0, on_air_until=None):
    """The twin's two facts: a line is not in hand until its promotion (shown 0, in_hand false), and the hold clip is refused
    'she is on the air' while the piece before is still drawn out (its tail)."""
    get0, stall0 = w.prep._get, w.stall

    def get(path):
        d = get0(path)
        if w.t < w.t0 + in_hand_after:
            d = dict(d, in_hand=False, shown_drawn_s=0.0, drawn_s=0.0)
        return d
    w.prep._get = get

    def stall(body):
        if (body.get("op") or "ask") == "ask" and on_air_until is not None and w.t < on_air_until:
            w.calls.append(("stall", "ask", json.loads(json.dumps(body)), round(w.t, 3), "refused"))
            return {"ok": False, "played": None, "why": "she is on the air"}
        return stall0(body)
    w.stall = stall
    import types  # noqa: F401
    return w


def _w(monkeypatch, tmp_path, text=S12, bank=TRUE_BANK, **kw):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    return _world(monkeypatch, tmp_path, text=text, start_bank=bank, rho=RHO_ARM, **kw)


def test_the_hold_is_sized_with_the_bank_at_the_true_open_not_the_first_polls_zero(monkeypatch, tmp_path):
    w = _w(monkeypatch, tmp_path)
    _gated(w, in_hand_after=0.8)
    monkeypatch.setattr(hs, "_stall_post", w.stall)
    w.wait(cap_s=3.0)
    v = hs._LINE["relief_valve"]
    assert v["act"] in ("hold", "loop")
    assert v["bank_s"] == pytest.approx(TRUE_BANK, abs=0.8)                       # the bank in hand at the open
    S = float(rv.speech_s(len(S12)))
    assert float(v["hold_s"]) <= S * (RHO_ARM - 1.0) * 1.12 + 0.05                # the piece part only, no floor part
    assert float(v["hold_s"]) < 0.40 * S


def test_a_line_that_is_never_promoted_is_decided_after_the_deferral_with_what_is_in_hand(monkeypatch, tmp_path):
    w = _w(monkeypatch, tmp_path, bank=0.0)
    _gated(w, in_hand_after=99.0)
    monkeypatch.setattr(hs, "_stall_post", w.stall)
    w.wait(cap_s=3.0)
    v = hs._LINE["relief_valve"]
    assert v["act"] in ("hold", "loop") and v["bank_s"] == 0.0
    assert (w.t - w.t0) >= 0.0 and w.posts and w.posts[0][2] - w.t0 <= 2.6        # decided within the deferral, not never


def test_quiet_is_not_deferred(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    w = _world(monkeypatch, tmp_path, rho=0.86, quiet=0.857, recent=(0.86, 0.87), start_bank=0.0)
    _gated(w, in_hand_after=0.8)
    monkeypatch.setattr(hs, "_stall_post", w.stall)
    w.wait(cap_s=3.0)
    assert not [p for p in w.posts if p[0] == "/line/valve"]                      # quiet: the old road, no hold


def test_the_arms_21_pieces_at_their_true_bank_keep_the_listeners_silence_under_his_ceiling(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    sil = 0.0
    for S in ARM:
        d = _dec(S, bank=TRUE_BANK, rho=RHO_ARM)
        assert d["act"] in ("hold", "loop", "none"), (S, d)
        h = float(d.get("hold_s") or 0.0) if d["act"] != "none" else 0.0
        assert h <= 0.31 * S, (S, h)                                              # every piece's hold under the dial's share
        sil += h + GAP
    assert sil / sum(ARM) <= 0.40, sil / sum(ARM)                                 # the listener's silence, gap included


def test_the_old_first_poll_figures_were_over_the_ceiling_the_red_the_foreman_measured(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    sil = sum(float(_dec(S, bank=0.0, rho=RHO_ARM).get("hold_s") or 0.0) + GAP for S in ARM)
    assert sil / sum(ARM) > 0.55                                                  # bank 0.0 at every open = 0.7 on the bench


# ---- the hold is the plain hold he passed, asked until the player takes it -------------------------------------------------

def test_a_hold_refused_on_the_air_is_asked_again_until_the_clip_plays(monkeypatch, tmp_path):
    w = _w(monkeypatch, tmp_path, text=S12 + " " + S12, bank=0.0)                 # a long piece: a real hold, not her loop
    _gated(w, in_hand_after=0.0, on_air_until=T0 + 2.6)                           # the piece before is drawn out for 2.6 s
    monkeypatch.setattr(hs, "_stall_post", w.stall)
    w.wait(cap_s=3.0)
    asks = w.asks()
    played = [a for a in asks if a[4] != "refused"]
    assert len(asks) >= 2 and played, asks
    assert played[0][2]["chain"]["valve"]["key"] == "v2-pause-hold"
    rest = float(played[0][2]["chain"]["valve"]["hold_s"])
    assert 0.5 < rest < float(hs._LINE["relief_valve"]["hold_s"])                 # the REMAINING hold, never past its time


def test_a_hold_whose_remainder_is_under_the_loop_rung_is_not_asked_late(monkeypatch, tmp_path):
    w = _w(monkeypatch, tmp_path, bank=0.0)
    _gated(w, in_hand_after=0.0, on_air_until=T0 + 99.0)                          # never off the air
    monkeypatch.setattr(hs, "_stall_post", w.stall)
    w.wait(cap_s=3.0)
    assert not [a for a in w.asks() if a[4] != "refused"]                         # no late clip: her loop holds the rest
    assert len(w.asks()) <= 40                                                    # and the ask is paced (0.2 s), not a spin


def test_a_hold_under_the_loop_rung_asks_no_clip_at_all(monkeypatch, tmp_path):
    w = _w(monkeypatch, tmp_path, text="He said so, and it was so.", bank=TRUE_BANK)
    _gated(w, in_hand_after=0.0)
    monkeypatch.setattr(hs, "_stall_post", w.stall)
    w.wait(cap_s=3.0)
    assert hs._LINE["relief_valve"]["act"] in ("loop", "none") and not w.asks()


# ==== V3: CREDIT THE GAP (the foreman 12-06: the service draws through the gap between two sounds) ========================
# hold = (bank needed - bank in hand) x rho - gap credit, never under 0. The credit is the QUIET gap (0.77 s, the layer's drop-in
# HOUSE_RELIEF_VALVE_LOAD_GAP_S; the repo default is 0 = V2's figures), not the 0.93-1.4 s heard on the bench: the floor takes up
# the difference. With the bank at the floor the listener's silence is S x (rho - 1).
GAP_BENCH = 0.93


def test_the_arms_21_pieces_with_the_gap_credited_land_at_or_under_a_third(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_LOAD_GAP_S", "0.77")
    sil = 0.0
    for S in ARM:
        d = _dec(S, bank=TRUE_BANK, rho=RHO_ARM)
        h = float(d.get("hold_s") or 0.0) if d["act"] != "none" else 0.0
        assert h >= 0.0 and h <= 0.2968 * S - 0.77 + 1e-6 or h == 0.0, (S, h)
        sil += h + GAP_BENCH
    assert sil / sum(ARM) <= 0.33, sil / sum(ARM)


def test_the_credit_is_off_in_the_repo_so_v2s_figures_stand(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_LOAD_GAP_S", raising=False)
    assert rv.load_gap_s() == 0.0
    d = _dec(10.4, bank=TRUE_BANK, rho=RHO_ARM)
    assert float(d["hold_s"]) == pytest.approx(10.4 * (RHO_ARM - 1.0), abs=0.05)


def test_a_credited_hold_under_the_loop_rung_is_her_loop_and_never_negative(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_LOAD_GAP_S", "0.77")
    d = _dec(4.2, bank=TRUE_BANK, rho=RHO_ARM)               # 1.25 s of piece part less 0.77 = 0.48
    assert d["act"] == "loop" and 0.0 <= d["hold_s"] < 1.5
    d = _dec(2.0, bank=TRUE_BANK, rho=RHO_ARM)               # 0.59 less 0.77: nothing bought
    assert d["hold_s"] >= 0.0 and d["act"] in ("loop", "none")


def test_the_credit_never_changes_the_transition_piece_or_the_dial(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_LOAD_GAP_S", "0.77")
    assert _dec(41.6)["act"] == "tiles" and _dec(41.6)["rule"] == "whole"
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.30")
    assert _dec(10.0, rho=1.35)["act"] == "tiles" and _dec(10.0, rho=1.35)["rule"] == "share"


def test_the_layers_dropin_carries_the_quiet_gap():
    t = (Path.home() / "agents/network/crissa/TOOLS/PERIODS-UNDER-LOAD-LAYER-20261206/111-periods-under-load-20261206.conf.bridge")
    if t.exists():
        assert "HOUSE_RELIEF_VALVE_LOAD_GAP_S=0.77" in t.read_text()


# ==== V4: THE TRUE BANK (the V3 bench, arm-valve-held-pul-pa, 12-06 01:2x; p8 and p11 of that arm) ==========================
# What the arm's own logs showed (p8): its house-speak waits for the speech lock, so the first poll IS the end of the sound before
# (117.75); the service reports the line "next" = in_hand TRUE with shown_drawn_s 0.0 because the line's sized hold (2 chunks) is
# subtracted from the shown count, while ONE chunk (1.12 s) is already drawn (chunk 1 at 115.06) and the promotion comes 0.19 s
# after the decision (117.94). So the V2 deferral never waited (in_hand was true) and the valve counted a bank of 0.0 for 1.12 s of
# real pictures. And a hold ended when the NET count reached a target that is a TOTAL bank. The valve bank is now the pictures
# drawn (drawn_s less the quiet lead) under load, in the decision and in the hold's end.

def _p8_world(monkeypatch, tmp_path, text=S12 + " " + S12, drawn=1.12, hold_n=2):
    w = _w(monkeypatch, tmp_path, text=text, bank=drawn)
    get0 = w.prep._get

    def get(path):
        d = get0(path)
        total = float(d["shown_drawn_s"])                           # the World's bank = pictures drawn
        return dict(d, in_hand=True, next=True, drawn_s=total, lead_chunks=0, hold_n=hold_n,
                    shown_drawn_s=round(max(0.0, total - hold_n * 1.12), 3))
    w.prep._get = get
    monkeypatch.setattr(hs, "_stall_post", w.stall)
    return w


def test_the_valve_counts_the_pictures_drawn_not_the_shown_count_net_of_the_sized_hold(monkeypatch, tmp_path):
    w = _p8_world(monkeypatch, tmp_path)
    w.wait(cap_s=3.0)
    v = hs._LINE["relief_valve"]
    assert v["bank_s"] == pytest.approx(1.12, abs=0.2), v               # was 0.0: the arm's p8 / p11 / p7 ...
    S = float(rv.speech_s(len(S12 + " " + S12)))
    full = (rv.bank_needed(S, RHO_ARM, FLOOR) - 0.0) * RHO_ARM                # the V3 hold at bank 0.0
    assert float(v["hold_s"]) < full - 1.0                                    # the shortfall only


def test_the_hold_ends_when_the_pictures_drawn_reach_the_target_not_the_net_count(monkeypatch, tmp_path):
    w = _p8_world(monkeypatch, tmp_path)
    t_open = w.t
    w.wait(cap_s=3.0)
    v = hs._LINE["relief_valve"]
    bank_at_open = 1.12
    due = (float(v["target_bank_s"]) - bank_at_open) * RHO_ARM                # drawing at 1/rho from the bank in hand
    assert (w.t - t_open) <= due + 1.2, (w.t - t_open, due)                    # was due + hold_n x 1.12 x rho = +2.9 s


def test_a_hold_refused_because_she_is_on_a_flourish_is_asked_again_when_it_ends(monkeypatch, tmp_path):
    w = _w(monkeypatch, tmp_path, text=S12 + " " + S12, bank=0.0)
    get0 = w.stall

    def stall(body):
        if (body.get("op") or "ask") == "ask" and w.t < T0 + 2.6:
            w.calls.append(("stall", "ask", json.loads(json.dumps(body)), round(w.t, 3), "refused"))
            return {"ok": False, "played": None, "why": "v2-fl-stretch is not a loop (a flourish or a slide plays to its end)"}
        return get0(body)
    monkeypatch.setattr(hs, "_stall_post", stall)
    w.wait(cap_s=3.0)
    played = [a for a in w.asks() if a[4] != "refused"]
    assert played and played[0][2]["chain"]["valve"]["key"] == "v2-pause-hold"


def test_every_load_path_ask_names_the_plain_hold_never_a_pool_clip_or_a_flourish(monkeypatch, tmp_path):
    w = _w(monkeypatch, tmp_path, text=S12 + " " + S12, bank=0.0)
    get0 = w.stall

    def stall(body):
        if (body.get("op") or "ask") == "ask" and w.t < T0 + 1.0:
            w.calls.append(("stall", "ask", json.loads(json.dumps(body)), round(w.t, 3), "refused"))
            return {"ok": False, "played": None, "why": "she is on the air"}
        return get0(body)
    monkeypatch.setattr(hs, "_stall_post", stall)
    w.wait(cap_s=3.0)
    asks = w.asks()
    assert len(asks) >= 2
    for a in asks:
        ch = a[2]["chain"]
        assert ch["valve"]["key"] == "v2-pause-hold" and ch["avoid"] == []
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_HOLD_KEY", "v2-pause-hold-x")
    assert rv.hold_key() == "v2-pause-hold-x"


def test_the_load_floor_is_a_switch_unset_means_the_valves_floor_and_the_dropin_does_not_set_it(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_LOAD_GAP_S", "0.77")
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_LOAD_FLOOR_S", raising=False)
    a = _dec(10.4, bank=1.12, rho=RHO_ARM)
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_LOAD_FLOOR_S", "1.12")
    b = _dec(10.4, bank=1.12, rho=RHO_ARM)
    assert float(a["hold_s"]) - float(b["hold_s"]) == pytest.approx((FLOOR - 1.12) * RHO_ARM, abs=0.05)
    assert float(b["hold_s"]) == pytest.approx(10.4 * (RHO_ARM - 1.0) - 0.77, abs=0.1)     # the piece part, less the gap
    t = (Path.home() / "agents/network/crissa/TOOLS/PERIODS-UNDER-LOAD-LAYER-20261206/111-periods-under-load-20261206.conf.bridge")
    if t.exists():
        assert "HOUSE_RELIEF_VALVE_LOAD_FLOOR_S" not in t.read_text()      # the bench decides the floor; the switch only exists


def test_the_valve_line_names_when_it_decided_what_it_counted_and_the_gap_credit(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_LOAD_GAP_S", "0.77")
    w = _p8_world(monkeypatch, tmp_path)
    w.wait(cap_s=3.0)
    v = hs._LINE["relief_valve"]
    for k in ("decided_at", "bank_basis", "gap_credit_s", "in_hand", "shown_s"):
        assert k in v, k
    assert v["bank_basis"] == "drawn" and v["gap_credit_s"] == 0.77 and v["shown_s"] == 0.0 and v["bank_s"] > 0.9
