"""THE PAUSE TRIGGER, ONE LONG BREATH (b26-pause-trigger-20261206, from df5590478; house-rails-cb's order 12-06; design share
DESIGN-20261206-pause-trigger-one-breath.md). His words: "she doesn't take the time until the smoothing algorithm tells her to" /
"better one breath to prevent 20 short pauses". One switch HOUSE_RELIEF_VALVE_TRIGGER (default off = df5590478 byte for byte).

  - the SERVICE keeps the flag (a latch with two marks): UP when the median of the last 5 chunks' rates is over 1.10 x the quiet rate
    (and over 1.0: she is really falling behind) AND the bank in hand is under LOW (3.4 s); DOWN when the bank is back at HIGH (8 s)
    or the load is gone (median under 1.05 x quiet). It publishes {flag, bank_s, rho_med, ...} in its valve record.
  - HOUSE-SPEAK asks at every piece open: flag down = no pause at all (the join as in quiet); flag up = ONE breath =
    (HIGH - bank) x rho - gap, capped by HOUSE_RELIEF_VALVE_MAX_S; then the service's flag falls as the bank refills.
No card, no port, nothing aloud."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from test_relief_valve_20261205 import fresh  # noqa: F401  (autouse: the reply-pieces file, the wall, the env)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))
import json  # noqa: E402
import relief_valve as rv  # noqa: E402

_spec = importlib.util.spec_from_file_location("flashhead_service_trig", ROOT / "scripts" / "flashhead-service.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)


# ---- the dials and the breath arithmetic (lib/relief_valve.py) -----------------------------------------------------------------
def test_switch_default_off_and_dials(monkeypatch):
    for k in list(__import__("os").environ):
        if k.startswith("HOUSE_RELIEF_VALVE_TRIGGER"):
            monkeypatch.delenv(k, raising=False)
    assert rv.trigger_on() is False
    assert (rv.trigger_n(), rv.trigger_low_s(), rv.trigger_high_s(), rv.trigger_up_rho(), rv.trigger_down_rho()) == (5, 3.4, 8.0, 1.10, 1.05)
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_TRIGGER", "1")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_TRIGGER_HIGH_S", "9")
    assert rv.trigger_on() is True and rv.trigger_high_s() == 9.0


def test_the_breath_length_for_a_bank_and_rho():
    # (HIGH - bank) x rho - gap: (8 - 3.0) x 1.279 - 0.77
    assert rv.breath_s(3.0, 1.279, high=8.0, gap=0.77, max_s=10.7) == pytest.approx(5.625, abs=0.001)
    assert rv.breath_s(0.0, 1.35, high=8.0, gap=0.77, max_s=16.0) == pytest.approx(10.03, abs=0.001)


def test_the_breath_is_capped_by_max_s():
    assert rv.breath_s(0.0, 1.35, high=8.0, gap=0.77, max_s=6.0) == 6.0


def test_no_breath_when_the_bank_is_already_at_high():
    assert rv.breath_s(8.2, 1.3, high=8.0, gap=0.77, max_s=10.7) == 0.0


def _rec(flag, bank=3.0):
    return {"on": True, "flag": flag, "bank_s": bank, "rho_med": 1.28, "n": 5}


def test_flag_down_is_no_pause_at_all():
    d = rv.decide_trigger(_rec(False, 5.0), 5.0, 1.279, at="period", cap_bank_s=9.44)
    assert d["act"] == "none" and d["rule"] == "trigger" and "flag is down" in d["why"]


def test_flag_up_takes_one_breath_to_the_high_mark(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_LOAD_GAP_S", "0.77")
    d = rv.decide_trigger(_rec(True, 3.0), 3.0, 1.279, at="period", cap_bank_s=9.44)
    assert d["act"] == "hold" and d["hold_s"] == pytest.approx(5.625, abs=0.01) and d["target_bank_s"] == 8.0 and d["rule"] == "trigger"


def test_a_short_breath_is_her_loop_not_a_clip():
    d = rv.decide_trigger(_rec(True, 7.5), 7.5, 1.279, at="period", cap_bank_s=9.44)
    assert d["act"] == "loop" and d["hold_s"] < 1.5


def test_the_target_never_passes_what_the_service_keeps():
    d = rv.decide_trigger(_rec(True, 1.0), 1.0, 1.3, at="period", cap_bank_s=6.0)
    assert d["target_bank_s"] == 6.0


def test_the_cap_limits_the_hold(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_MAX_S", "4")
    d = rv.decide_trigger(_rec(True, 0.5), 0.5, 1.35, at="period", cap_bank_s=9.44)
    assert d["act"] == "hold" and d["hold_s"] == 4.0


def test_no_trigger_record_means_the_old_decision(monkeypatch):
    assert rv.decide_trigger(None, 3.0, 1.3, at="period", cap_bank_s=9.0) is None
    assert rv.decide_trigger({"on": False}, 3.0, 1.3, at="period", cap_bank_s=9.0) is None


# ---- the flag (the latch in the service) ---------------------------------------------------------------------------------------
def _lat(**kw):
    return S.ValveTrigger(**kw)


QUIET = 0.9


def test_one_slow_chunk_never_trips_it():
    t = _lat()
    assert t.update([0.9, 0.9, 0.9, 0.9, 2.5], bank_s=1.0, quiet=QUIET) is False


def test_three_slow_chunks_with_a_low_bank_trip_it():
    t = _lat()
    assert t.update([0.9, 0.9, 1.4, 1.4, 1.4], bank_s=2.0, quiet=QUIET) is True


def test_a_window_of_fewer_than_five_chunks_never_trips():
    t = _lat()
    assert t.update([1.4, 1.4, 1.4, 1.4], bank_s=0.5, quiet=QUIET) is False


def test_slow_chunks_with_a_healthy_bank_do_not_trip():
    t = _lat()
    assert t.update([1.4] * 5, bank_s=6.0, quiet=QUIET) is False


def test_slow_but_still_under_one_is_not_falling_behind():
    t = _lat()
    assert t.update([0.97] * 5, bank_s=1.0, quiet=0.85) is False          # 1.14 x quiet but the drawing still keeps up


def test_once_up_it_stays_up_between_the_marks():
    t = _lat()
    t.update([1.4] * 5, bank_s=2.0, quiet=QUIET)
    assert t.update([1.4] * 5, bank_s=5.0, quiet=QUIET) is True


def test_it_comes_down_when_the_bank_is_back_at_high_even_with_the_load_still_on():
    t = _lat()
    t.update([1.4] * 5, bank_s=2.0, quiet=QUIET)
    assert t.update([1.4] * 5, bank_s=8.1, quiet=QUIET) is False


def test_it_comes_down_when_the_load_is_gone_at_any_bank():
    t = _lat()
    t.update([1.4] * 5, bank_s=2.0, quiet=QUIET)
    assert t.update([0.9] * 5, bank_s=2.0, quiet=QUIET) is False


def test_one_breath_then_quiet_for_the_next_pieces_though_the_load_stays():
    t = _lat()
    seq = []
    for bank in (3.0, 2.0, 8.2, 7.0, 6.0, 5.0, 4.0):               # trips at 2.0 (<3.4), the breath refills to 8.2, then it drains
        seq.append(t.update([1.4] * 5, bank_s=bank, quiet=QUIET))
    assert seq == [True, True, False, False, False, False, False]  # (3.0 is under LOW: up at once); no second flag until LOW again
    assert t.update([1.4] * 5, bank_s=3.0, quiet=QUIET) is True    # the bank has fallen to the low mark again: the next breath


def test_every_number_is_a_dial():
    t = _lat(n=3, low_s=2.0, high_s=6.0, up_rho=1.2, down_rho=1.0)
    assert t.update([1.3, 1.3, 1.3], bank_s=1.5, quiet=0.9) is True
    assert t.update([1.3, 1.3, 1.3], bank_s=6.1, quiet=0.9) is False


# ---- the service publishes it, only with its switch ----------------------------------------------------------------------------
def _hub(monkeypatch, **cfg):
    import base64
    monkeypatch.setattr(S, "say", lambda *a, **k: None)
    c = dict(S.DEFAULTS, relief_valve=True, tail_chunks=2, queued_ahead=True, prepare_next=True, **cfg)

    class Clock:
        t = 1000.0
        def __call__(self): return self.t
    hub = S.Hub(25.0, 28, 448, None, c, clock=Clock())
    hub.ready = True
    return hub


def test_off_the_valve_record_has_no_trigger_key(monkeypatch):
    hub = _hub(monkeypatch)
    with hub.lock:
        f = hub._valve_fields("L", None)
    assert "trigger" not in f


def test_on_the_valve_record_carries_the_flag_and_the_numbers(monkeypatch):
    hub = _hub(monkeypatch, valve_trigger=True)
    hub.draw_s = [1.0, 1.0, 1.6, 1.6, 1.6]
    hub.draw_at = hub.clock()
    with hub.lock:
        f = hub._valve_fields("L", None)
    t = f["trigger"]
    assert set(t) >= {"on", "flag", "bank_s", "rho_med", "n", "low_s", "high_s"} and t["on"] is True
    assert t["rho_med"] == pytest.approx(1.6 / 1.12, abs=0.01)


def test_the_switch_is_read_from_the_env_key():
    assert S.ENV_KEYS["valve_trigger"] == "HOUSE_RELIEF_VALVE_TRIGGER" and "valve_trigger" in S.BOOL_KEYS and S.DEFAULTS["valve_trigger"] is False


# ---- house-speak: the decision at a piece's open -------------------------------------------------------------------------------
def _plan(monkeypatch, trigger, got=3.0, recent=(1.28,) * 4):
    import test_relief_valve_20261205 as T
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_TRIGGER", "1" if trigger is not None else "0")
    w = T.World(monkeypatch, rho=1.279, quiet=0.89, recent=recent)
    vs = {"dec": "full", "size": 512, "quiet_s": 1.0, "rho_quiet": 0.89, "recent_rho": list(recent), "writing": None, "cap_bank_s": 10.0,
          "ahead_s": 0.0}
    if trigger is not None:
        vs["trigger"] = trigger
    w.prep.valve_state = vs
    w.prep.in_hand = True
    return T.hs._valve_plan(w.prep, got, lambda: w.t, text=T.PIECE[:150].rsplit(' ', 1)[0] + '.')      # a sentence-sized piece


def test_house_speak_flag_down_no_hold_with_the_trigger_on(monkeypatch):
    d = _plan(monkeypatch, _rec(False, 5.0), got=5.0)
    assert d["act"] == "none" and d.get("rule") == "trigger"


def test_house_speak_flag_up_takes_one_breath(monkeypatch):
    d = _plan(monkeypatch, _rec(True, 3.0), got=3.0)
    assert d["act"] == "hold" and d.get("rule") == "trigger" and 4.0 < d["hold_s"] < 7.0


def test_house_speak_switch_off_is_the_old_decision(monkeypatch):
    d = _plan(monkeypatch, None, got=3.0)
    assert d.get("rule") != "trigger"


# ---- the breath's fill: his picked clips, whole, chained (HOUSE_RELIEF_VALVE_BREATH_CLIPS) ---------------------------------------
import random
# the lengths are read from the library's frames at 24 fps (crissa-desk-v2): fist 76, sip-quick 77, swallow 89, hair 163, stall-sip 107
LIB = {"v2-pause-fist": 3.167, "v2-pause-sip-quick": 3.208, "v2-pause-swallow": 3.708, "v2-pause-hair": 6.792, "v2-stall-sip": 4.458,
       "v2-pause-hold": 3.292}


def test_breath_clips_switch_default_off(monkeypatch):
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_BREATH_CLIPS", raising=False)
    assert rv.breath_clips_on() is False
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BREATH_CLIPS", "1")
    assert rv.breath_clips_on() is True


def test_a_10s_breath_is_two_or_three_whole_clips_and_a_remainder():
    for seed in range(30):
        p = rv.plan_breath_chain(10.0, LIB, hold_key="v2-pause-hold", rng=random.Random(seed))
        assert 2 <= len(p["chain"]) <= 3
        assert sum(p["clip_s"]) + p["remainder_s"] == pytest.approx(10.0, abs=0.01)
        assert all(k != "v2-pause-hold" for k in p["chain"])


def test_a_3s_breath_is_one_short_clip_or_the_hold():
    p = rv.plan_breath_chain(3.2, LIB, hold_key="v2-pause-hold", rng=random.Random(1))
    assert len(p["chain"]) == 1 and p["chain"][0] in ("v2-pause-fist", "v2-pause-sip-quick") and p["remainder"] in ("none", "loop")
    p = rv.plan_breath_chain(3.0, LIB, hold_key="v2-pause-hold")
    assert p["chain"] == [] and p["remainder"] == "hold"                # nothing fits whole: the plain hold, as today


def test_the_same_clip_never_twice_running():
    for seed in range(60):
        p = rv.plan_breath_chain(16.0, LIB, hold_key="v2-pause-hold", last="v2-pause-fist", rng=random.Random(seed))
        ch = ["v2-pause-fist"] + p["chain"]
        assert all(a != b for a, b in zip(ch, ch[1:]))


def test_never_cut_mid_action_the_chain_never_passes_the_breath():
    for seed in range(40):
        p = rv.plan_breath_chain(7.0, LIB, hold_key="v2-pause-hold", rng=random.Random(seed))
        assert sum(p["clip_s"]) <= 7.0 + 1e-6


def test_the_list_comes_from_the_library_not_from_code():
    p = rv.plan_breath_chain(5.0, {"only-clip": 2.0, "v2-pause-hold": 3.0}, hold_key="v2-pause-hold", rng=random.Random(0))
    assert set(p["chain"]) == {"only-clip"} or p["chain"] == []
    assert rv.plan_breath_chain(5.0, {}, hold_key="v2-pause-hold")["chain"] == []


def test_a_remainder_under_the_loop_rung_is_her_loop():
    p = rv.plan_breath_chain(3.6, {"a": 3.0, "b": 3.0}, hold_key="h", rng=random.Random(0), loop_max=1.5)
    assert p["chain"] == ["a"] or p["chain"] == ["b"]
    assert p["remainder"] == "loop"


# ---- the breath tail: one tail chunk before a breath, none at a plain join (HOUSE_FLASHHEAD_VALVE_BREATH_TAIL) --------------------
def _tail_hub(monkeypatch, **cfg):
    hub = _hub(monkeypatch, valve_no_tail=True, **cfg)
    hub.next = object()
    class Snd:  # a marked piece on the air
        valve_pause = True; valve_breath = False; unscheduled = False; reported = False
    s = Snd(); hub.sound = s
    s.final = lambda idle: False
    return hub, s


def test_breath_tail_off_a_marked_piece_keeps_no_tail(monkeypatch):
    hub, s = _tail_hub(monkeypatch)
    s.valve_breath = True
    assert hub._tails_for(s) == 0                                      # df5590478 byte for byte


def test_breath_tail_on_a_piece_with_a_breath_next_keeps_exactly_one(monkeypatch):
    hub, s = _tail_hub(monkeypatch, valve_breath_tail=True)
    s.valve_breath = True
    assert hub._tails_for(s) == 1


def test_breath_tail_on_no_breath_next_no_tail(monkeypatch):
    hub, s = _tail_hub(monkeypatch, valve_breath_tail=True)
    s.valve_breath = False
    assert hub._tails_for(s) == 0


def test_breath_tail_switch_is_read_from_env():
    assert S.ENV_KEYS["valve_breath_tail"] == "HOUSE_FLASHHEAD_VALVE_BREATH_TAIL" and S.DEFAULTS["valve_breath_tail"] is False
    assert S.DEFAULTS["breath_start_frame"] == 0


def test_breath_pool_falls_back_to_the_stall_role():
    roles = {"stall": ["v2-stall-keys", "v2-pause-fist"], "pause_short": ["v2-pause-hold"]}
    lens = {"v2-stall-keys": 4.1, "v2-pause-fist": 3.167}
    assert rv.breath_pool(roles, lens, hold_key="v2-pause-hold") == lens


def test_breath_role_wins_over_stall():
    roles = {"stall": ["v2-stall-keys", "v2-pause-fist"], "breath": ["v2-pause-fist", "v2-pause-hair"]}
    lens = {"v2-stall-keys": 4.1, "v2-pause-fist": 3.167, "v2-pause-hair": 6.792}
    assert set(rv.breath_pool(roles, lens)) == {"v2-pause-fist", "v2-pause-hair"}


# ---- PRIORITY: TASKS = every spoken piece whole to tiles, read at each piece's open ---------------------------------------------
def _prio(monkeypatch, tmp_path, value):
    f = tmp_path / "house-wall-ascii.prefs.json"
    if value is not None:
        f.write_text('{"priority": "%s"}' % value)
    monkeypatch.setenv("HOUSE_FACE_FIRST_PRIORITY_FILE", str(f))
    return f


def test_priority_default_is_speech(monkeypatch, tmp_path):
    _prio(monkeypatch, tmp_path, None)
    assert rv.priority_tasks() is False
    _prio(monkeypatch, tmp_path, "speech")
    assert rv.priority_tasks() is False


def test_tasks_no_longer_sends_a_piece_whole_to_tiles(monkeypatch, tmp_path):
    """His word 12-06: in Tasks her face takes the normal ladder (the trigger, one breath, tiles past the ceiling)."""
    _prio(monkeypatch, tmp_path, "tasks")
    assert not hasattr(rv, "decide_priority_tasks")
    d = _plan(monkeypatch, _rec(True, 3.0), got=3.0)
    assert d["act"] == "hold" and d.get("rule") == "trigger"


def test_speech_is_as_today(monkeypatch, tmp_path):
    _prio(monkeypatch, tmp_path, "speech")
    d = _plan(monkeypatch, _rec(True, 3.0), got=3.0)
    assert d["act"] == "hold" and d.get("rule") == "trigger"


def test_a_flip_mid_reply_never_splits_a_piece(monkeypatch, tmp_path):
    """The decision is cached per piece at its open: a flip after the open (Speech -> Tasks, slider 30) changes nothing for that piece."""
    import test_relief_valve_20261205 as T
    f = _prio(monkeypatch, tmp_path, "speech")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    w = T.World(monkeypatch, rho=1.279, quiet=0.89, recent=(1.28,) * 4)
    w.prep.valve_state = {"dec": "full", "size": 512, "quiet_s": 1.0, "rho_quiet": 0.89, "recent_rho": [1.28] * 4, "writing": None,
                          "cap_bank_s": 10.0, "ahead_s": 0.0}
    w.prep.in_hand = True
    first = T.hs._valve_plan(w.prep, 3.0, lambda: w.t)
    f.write_text('{"priority": "tasks", "pause_share_pct": 30}')
    assert T.hs._valve_plan(w.prep, 3.0, lambda: w.t) is first               # the same piece: unchanged


def test_the_valve_path_and_the_menu_agree_under_a_kit_home(monkeypatch, tmp_path):
    monkeypatch.delenv("HOUSE_FACE_FIRST_PRIORITY_FILE", raising=False)
    monkeypatch.delenv("HOUSE_WALL_PREFS", raising=False)
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    monkeypatch.setitem(sys.modules, "house_wall_prefs", None)
    assert rv.priority_path() == str(tmp_path / "house-wall-ascii.prefs.json")


def test_a_piece_too_long_for_one_breath_goes_whole_to_tiles_the_a3_fault():
    """Bench a3: paragraph pieces of 32-46 s need 10-13 s of bank; one breath refills 8 s: tiles whole, never a drawn start and a fall."""
    d = rv.decide_trigger(_rec(True, 3.0), 3.0, 1.3, at="paragraph", cap_bank_s=9.44, piece_s=40.0)
    assert d["act"] == "tiles" and d["rule"] == "whole"


def test_a_sentence_piece_fits_one_breath_and_still_breathes():
    d = rv.decide_trigger(_rec(True, 3.0), 3.0, 1.3, at="period", cap_bank_s=9.44, piece_s=10.0)
    assert d["act"] == "hold" and d["rule"] == "trigger"


# ---- THE BREATH CHAIN IN THE PLAYER (per-ask: the first clip is played, the rest are queued whole before the plate) ---------------
def _bworld(monkeypatch, breath):
    import importlib.util
    sp = importlib.util.spec_from_file_location("stall_play_world_bc", ROOT / "tests" / "test_stall_play_20261129.py")
    W = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(W)
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_PLAY", "HOUSE_SPEAK_INREPLY_SILENT_FILL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    if breath:
        monkeypatch.setenv("HOUSE_RELIEF_VALVE_BREATH_CLIPS", "1")
    else:
        monkeypatch.delenv("HOUSE_RELIEF_VALVE_BREATH_CLIPS", raising=False)
    st, ph, clock, _ = W._world(roles={"stall": list(W.STALLS)})
    return W, st, ph, clock


def test_player_breath_chain_plays_more_than_one_whole_clip(monkeypatch):
    W, st, ph, clock = _bworld(monkeypatch, True)
    hold = "v2-stall-smile"
    out = st.ask(ph, 20.0, "r1-2-p5", W.ANCHORS, chain={"hold": "r1-2-p5", "avoid": [], "n": 1, "context": "paused", "rung": "long",
                                                         "valve": {"key": hold, "hold_s": 20.0, "breath": True}})
    assert out.get("played") and out["played"] != hold and out["valve"].get("breath") is True
    assert len(out["breath"]["chain"]) >= 2 and out["breath"]["chain"][0] == out["played"]
    assert all(a != b for a, b in zip(out["breath"]["chain"], out["breath"]["chain"][1:]))      # never the same twice running


def test_player_breath_chain_off_is_the_plain_hold(monkeypatch):
    W, st, ph, clock = _bworld(monkeypatch, False)
    hold = "v2-stall-smile"
    out = st.ask(ph, 8.9, "r1-2-p5", W.ANCHORS, chain={"hold": "r1-2-p5", "avoid": [], "n": 1, "context": "paused", "rung": "long",
                                                        "valve": {"key": hold, "hold_s": 8.9, "breath": True}})
    assert out["played"] == hold and "breath" not in out


# ---- cb's read-back faults F1 (his 40 % ceiling), F2 (the service decides the breath tail), F3 (flag down is not always safe) ------
def test_f1_share_ceiling_breathes_at_1_35_and_goes_to_tiles_at_1_6(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_LOAD_GAP_S", "0.77")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE_COUNTS_TAIL", "1")
    lo = rv.decide_trigger(_rec(True, 3.0), 3.0, 1.35, at="period", cap_bank_s=9.44, piece_s=8.0)
    assert lo["act"] in ("hold", "loop") and lo["rule"] == "trigger"
    hi = rv.decide_trigger(_rec(True, 3.0), 3.0, 1.6, at="period", cap_bank_s=9.44, piece_s=8.0)
    assert hi["act"] == "tiles" and hi["rule"] == "share" and "ceiling" in hi["why"] and hi["share"] > 0.40


def test_f1_share_dial_off_is_as_before(monkeypatch):
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_SHARE", raising=False)
    d = rv.decide_trigger(_rec(True, 3.0), 3.0, 2.0, at="period", cap_bank_s=9.44, piece_s=8.0)
    assert d["act"] in ("hold", "loop")


def test_f3_flag_down_but_the_pieces_own_drain_exceeds_the_bank_takes_the_breath(monkeypatch):
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_SHARE", raising=False)
    d = rv.decide_trigger(_rec(False, 3.6), 3.6, 1.35, at="period", cap_bank_s=9.44, piece_s=16.0)   # drain 4.15 s > bank 3.6
    assert d["act"] in ("hold", "loop") and d["rule"] == "trigger-need"


def test_f3_flag_down_and_the_bank_carries_the_piece_is_no_pause(monkeypatch):
    d = rv.decide_trigger(_rec(False, 7.0), 7.0, 1.2, at="period", cap_bank_s=9.44, piece_s=8.0)    # drain 1.33 s
    assert d["act"] == "none" and d["rule"] == "trigger"


def test_f2_the_service_decides_the_breath_tail_by_its_own_flag(monkeypatch):
    hub, s = _tail_hub(monkeypatch, valve_breath_tail=True, valve_trigger=True)
    s.valve_breath = False                                   # house-speak's mark has not come yet (it arrives after the last chunk)
    hub.valve_trigger = True
    hub._trig.flag = True
    assert hub._tails_for(s) == 1 and s.breath_tail_drawn is True
    hub._trig.flag = False
    s.breath_tail_drawn = False
    assert hub._tails_for(s) == 0


# ---- THE CEILING SLIDER (stored key pause_share_pct, 30-100 step 10; read only while Priority = Tasks) -----------------------------------
def _slider(monkeypatch, tmp_path, value=None, priority="tasks"):
    f = tmp_path / "prefs.json"
    f.write_text(json.dumps(dict(({"pause_share_pct": value} if value is not None else {}), priority=priority)))
    monkeypatch.setenv("HOUSE_FACE_FIRST_PRIORITY_FILE", str(f))
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_SHARE", raising=False)


def test_no_setting_behaves_as_today_the_env_alone(monkeypatch, tmp_path):
    _slider(monkeypatch, tmp_path)
    assert rv.share_dial() == 0.0
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    assert rv.share_dial() == 0.40


def test_tasks_slider_value_wins_over_the_env(monkeypatch, tmp_path):
    _slider(monkeypatch, tmp_path, 70)
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    assert rv.share_dial() == 0.70


def test_speech_ignores_the_stored_value_and_keeps_the_fixed_ceiling(monkeypatch, tmp_path):
    _slider(monkeypatch, tmp_path, 100, priority="speech")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    assert rv.share_dial() == 0.40
    _slider(monkeypatch, tmp_path, 30, priority="speech")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    assert rv.share_dial() == 0.40


def test_slider_is_clamped_to_30_to_100_and_steps_round_down(monkeypatch, tmp_path):
    _slider(monkeypatch, tmp_path, 250)
    assert rv.share_dial() == 1.0
    _slider(monkeypatch, tmp_path, 47)
    assert rv.share_dial() == 0.40
    _slider(monkeypatch, tmp_path, 0)
    assert rv.share_dial() == 0.30
    _slider(monkeypatch, tmp_path, -5)
    assert rv.share_dial() == 0.30


def test_slider_mapping_is_one_place_and_round_trips():
    assert (rv.SLIDER_MIN_PCT, rv.SLIDER_MAX_PCT, rv.SLIDER_STEP_PCT, rv.SLIDER_DEFAULT_PCT) == (30, 100, 10, 40)
    assert [rv.share_to_slider(rv.slider_to_share(p)) for p in range(30, 101, 10)] == list(range(30, 101, 10))


def test_tasks_with_100_at_rho_1_6_still_breathes_and_with_30_at_1_35_goes_to_tiles(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_LOAD_GAP_S", "0.77")
    _slider(monkeypatch, tmp_path, 100)
    assert rv.decide_trigger(_rec(True, 3.0), 3.0, 1.6, at="period", cap_bank_s=9.44, piece_s=6.0)["act"] in ("hold", "loop")
    _slider(monkeypatch, tmp_path, 30)
    d = rv.decide_trigger(_rec(True, 3.0), 3.0, 1.35, at="period", cap_bank_s=9.44, piece_s=8.0)
    assert d["act"] == "tiles" and d["rule"] == "share"


def test_the_flag_trips_on_the_draw_rate_alone_a_game_or_render_on_the_card():
    """The latch reads only the chunk draw times, the bank and the quiet time: no brain signal. Load from outside her brain (a game, a
    render) slows the draws the same way, so the flag trips with the brain idle."""
    t = _lat()
    assert t.update([1.5, 1.5, 1.5, 1.5, 1.5], bank_s=2.0, quiet=QUIET) is True


# ---- K1T1 t1 (12-06): a breath before 21 of 23 pieces, no clip played, no breath_tail line ----------------------------------------------
def test_taking_a_breath_clears_the_flag_and_it_rearms_only_under_the_low_mark():
    t = _lat()
    assert t.update([1.5] * 5, bank_s=2.0, quiet=QUIET) is True
    assert t.update([1.5] * 5, bank_s=5.6, quiet=QUIET) is True            # the bank sits at 5.6 s at every open: it never reaches 8.0
    t.take_breath()
    assert t.flag is False
    assert t.update([1.5] * 5, bank_s=5.6, quiet=QUIET) is False           # still slow, bank over the low mark: no second breath
    assert t.update([1.5] * 5, bank_s=2.0, quiet=QUIET) is True            # under the low mark while slow: armed again


def test_the_breath_mark_posted_to_the_service_clears_the_flag(monkeypatch):
    hub = _hub(monkeypatch, valve_trigger=True)
    hub._trig.flag = True
    hub._trig.take_breath()
    assert hub._trig.flag is False


def test_breath_tail_is_decided_by_the_flag_when_the_mark_has_not_come(monkeypatch):
    hub, s = _tail_hub(monkeypatch, valve_breath_tail=True, valve_trigger=True)
    s.valve_pause = False                                                  # house-speak's mark comes with the NEXT open, after this
    hub._trig.flag = True                                                  # the service's own flag at hand-out
    monkeypatch.setattr(hub, "_trigger_tick", lambda: None)
    assert hub._tails_for(s) == 1 and s.breath_tail_drawn is True
    hub._trig.flag = False
    s.breath_tail_drawn = False
    assert hub._tails_for(s) == hub.tail_chunks                            # no breath expected: today's tail count


def test_the_retry_ask_that_plays_carries_the_breath_flag():
    src = (ROOT / "scripts" / "house-speak.py").read_text(encoding="utf-8")
    i = src.index("def _valve_retry"); j = src.index("def _valve_mark_pause_on")
    assert '{"breath": True}' in src[i:j] and "breath_clips_on()" in src[i:j]


def test_the_breath_is_sized_to_what_the_piece_can_hold_not_to_8(monkeypatch):
    """cb's ruling a: sentence pieces of 2.2 / 4.5 / 6.7 s at a bank of 2.0 give breaths sized to their own bound, never to 8.0."""
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_SHARE", raising=False)
    trig = {"on": True, "flag": True, "armings": 1, "breaths": 0}
    got = {}
    for p in (2.2, 4.5, 6.7):
        d = rv.decide_trigger(trig, 2.0, 1.3, at="period", cap_bank_s=9.44, piece_s=p)
        got[p] = d
        assert d["target_bank_s"] <= max(2.0, p) + 1e-6 and d["target_bank_s"] < 8.0 and d["bound"] == "piece", d
    assert got[4.5]["hold_s"] < got[6.7]["hold_s"]
    assert got[2.2]["act"] in ("none", "loop") and got[2.2]["hold_s"] < 1.0       # almost nothing to buy: the bank already holds the piece


def test_a_piece_longer_than_high_keeps_the_high_bound_and_the_record_counts(monkeypatch):
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_SHARE", raising=False)
    d = rv.decide_trigger({"on": True, "flag": True, "armings": 3, "breaths": 2}, 2.0, 1.3, at="period", cap_bank_s=9.44, piece_s=8.5)
    assert d["bound"] == "high" and d["target_bank_s"] == 8.0 and (d["armings"], d["breaths"]) == (3, 2)


def test_the_trigger_counts_armings_and_breaths():
    t = _lat()
    t.update([1.5] * 5, bank_s=2.0, quiet=QUIET); t.take_breath()
    t.update([1.5] * 5, bank_s=5.6, quiet=QUIET)                            # the bank seen over LOW ends the cooling (F4)
    t.update([1.5] * 5, bank_s=2.0, quiet=QUIET); t.take_breath()
    assert (t.armings, t.breaths) == (2, 2)


# ---- cb's ruling c: the breath's first ask is timed to the previous sound's end (prev_end_at) --------------------------------------------
def _hs():
    import test_relief_valve_20261205 as T
    return T.hs


def test_the_first_ask_waits_for_the_service_prev_end_and_the_hold_clock_starts_then():
    hs = _hs(); t = [100.0]; slept = []
    def sleep(w): slept.append(w); t[0] += w
    w = hs._valve_wait_prev_end({"ok": True, "prev_end_at": 100.45}, {"act": "hold"}, lambda: t[0], sleep)
    assert abs(w - 0.45) < 1e-9 and slept == [w] and t[0] >= 100.45


def test_a_late_or_missing_end_waits_not_at_all_the_retry_stays_the_safety_net():
    hs = _hs()
    never = lambda w: (_ for _ in ()).throw(AssertionError("must not sleep"))
    assert hs._valve_wait_prev_end({"prev_end_at": 99.0}, {"act": "hold"}, lambda: 100.0, never) == 0.0
    assert hs._valve_wait_prev_end({"ok": True}, {"act": "hold"}, lambda: 100.0, never) == 0.0
    assert hs._valve_wait_prev_end(None, {"act": "hold"}, lambda: 100.0, never) == 0.0
    assert hs._valve_wait_prev_end({"prev_end_at": 105.0}, {"act": "loop"}, lambda: 100.0, never) == 0.0     # only a hold waits


def test_the_wait_is_capped():
    hs = _hs(); slept = []
    hs._valve_wait_prev_end({"prev_end_at": 130.0}, {"act": "hold"}, lambda: 100.0, slept.append)
    assert slept == [hs.VALVE_PREV_END_MAX_S]


def test_the_service_names_the_previous_sound_end_only_when_one_is_on_the_air(monkeypatch):
    hub = _hub(monkeypatch)
    with hub.lock:
        assert hub._prev_end_fields(object()) == {}                       # nothing on the air
        class Snd:
            unscheduled = False; reported = False; sr = 24000; buf = type("B", (), {"size": 24000})(); sound_n = 24000
            def final(self, idle): return False
        hub.sound = Snd()
        assert hub._prev_end_fields(object()) == {}                       # its end is not known yet
        hub.sound.reported = True
        assert hub._prev_end_fields(object()) == {}                       # already done: nothing to wait for


# ---- F4 (cb's read-back): UP is an EDGE after a breath: cooling until the bank has been seen at or above LOW ---------------------------
def test_f4_no_rearm_during_the_breath_while_the_bank_climbs():
    t = _lat()
    t.update([1.5] * 5, bank_s=2.0, quiet=QUIET)
    assert t.flag and t.armings == 1
    t.take_breath()
    assert t.flag is False and t.cooling is True
    for bank in (2.2, 2.2, 3.4, 5.6):                       # five slow chunks while the breath fills the bank
        t.update([1.5] * 5, bank_s=bank, quiet=QUIET)
        assert t.flag is False and t.armings == 1, bank
    assert t.cooling is False                               # the bank was seen at LOW (3.4): armed again


def test_f4_later_the_bank_falls_while_slow_arms_once_more():
    t = _lat()
    t.update([1.5] * 5, bank_s=2.0, quiet=QUIET); t.take_breath()
    for bank in (3.4, 5.6):
        t.update([1.5] * 5, bank_s=bank, quiet=QUIET)
    t.update([1.5] * 5, bank_s=3.0, quiet=QUIET)
    assert t.flag is True and t.armings == 2


def test_f4_a_breath_for_a_short_piece_never_reaches_low_no_rearm_from_that_level():
    t = _lat()
    t.update([1.5] * 5, bank_s=2.0, quiet=QUIET); t.take_breath()
    for bank in (2.2, 2.2, 2.2, 2.2):
        t.update([1.5] * 5, bank_s=bank, quiet=QUIET)
    assert t.flag is False and t.cooling is True and t.armings == 1
    # the next long piece is handled by trigger-need (flag down, its drain over the bank), not by a re-arm
    d = rv.decide_trigger({"on": True, "flag": False, "cooling": True, "armings": 1, "breaths": 1}, 2.2, 1.35, at="period", cap_bank_s=9.44, piece_s=16.0)
    assert d["rule"] in ("trigger-need", "share", "whole")


def test_f4_the_load_going_away_ends_the_cooling():
    t = _lat()
    t.update([1.5] * 5, bank_s=2.0, quiet=QUIET); t.take_breath()
    t.update([0.9] * 5, bank_s=2.0, quiet=QUIET)
    assert t.cooling is False


def test_prev_end_at_uses_the_recorded_tail_count_and_changes_no_state(monkeypatch):
    """cb's read-back: a line that drew its breath tail (1) and one that drew none (0) each give prev_end_at from the recorded count;
    the call neither re-decides the tail nor touches breath_tail_drawn."""
    hub = _hub(monkeypatch)
    monkeypatch.setattr(hub, "chunk_wall", lambda s, n: 1000.0 + n * 1.12)
    monkeypatch.setattr(hub, "_n_sound", lambda s, ns: 5)
    def snd(tails):
        class Snd:
            unscheduled = False; reported = False; sr = 24000; breath_tail_drawn = False; tails_last = tails
            def final(self, idle): return True
        return Snd()
    def boom(*a, **k): raise AssertionError("_prev_end_fields must not decide a tail again")
    monkeypatch.setattr(hub, "_tails_for", boom)
    with hub.lock:
        a, b = snd(1), snd(0)
        hub.sound = a
        assert hub._prev_end_fields(object()) == {"prev_end_at": round(1000.0 + 6 * 1.12, 4)} and a.breath_tail_drawn is False
        hub.sound = b
        assert hub._prev_end_fields(object()) == {"prev_end_at": round(1000.0 + 5 * 1.12, 4)} and b.breath_tail_drawn is False
        none = snd(None)
        hub.sound = none
        assert hub._prev_end_fields(object()) == {}                       # nothing decided yet: no promise


def test_the_tail_switch_alone_does_not_change_the_share_arithmetic(monkeypatch):
    """fold4 (cb 12-06): the tail ships ON for the drawing service; the speaking side's share count has its own switch (off), as on his Wall."""
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE", "0.40")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_LOAD_GAP_S", "0.77")
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_SHARE_COUNTS_TAIL", raising=False)
    monkeypatch.delenv("HOUSE_FLASHHEAD_VALVE_BREATH_TAIL", raising=False)
    a = rv.decide_trigger(_rec(True, 3.0), 3.0, 1.45, at="period", cap_bank_s=9.44, piece_s=8.0)
    monkeypatch.setenv("HOUSE_FLASHHEAD_VALVE_BREATH_TAIL", "1")
    b = rv.decide_trigger(_rec(True, 3.0), 3.0, 1.45, at="period", cap_bank_s=9.44, piece_s=8.0)
    assert a.get("share") == b.get("share") and a["act"] == b["act"] and rv.breath_tail_on() is True
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SHARE_COUNTS_TAIL", "1")
    c = rv.decide_trigger(_rec(True, 3.0), 3.0, 1.45, at="period", cap_bank_s=9.44, piece_s=8.0)
    assert c.get("share", 0) >= (a.get("share") or 0)
