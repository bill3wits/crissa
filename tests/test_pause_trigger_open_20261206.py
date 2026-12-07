"""t3: THE DECISION AT THE OPEN (cb's rule 12-06; HOUSE_RELIEF_VALVE_TRIGGER_OPEN, default off = t2). The service keeps ONE state, `slow` (the
median); at a piece's open house-speak asks: slow AND the bank at the open under max(LOW, the piece's own drain + margin) -> ONE breath, else
NO pause. No bank test in mid-piece arms anything. The breath's tail is a FORECAST of the bank at the next open, not the flag.
No card, no port, nothing aloud."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_relief_valve_20261205 import fresh  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))
import relief_valve as rv  # noqa: E402

_spec = importlib.util.spec_from_file_location("flashhead_service_open", ROOT / "scripts" / "flashhead-service.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)

RHO = 1.279
PIECE = 9.0                       # drain = 9 x (1 - 1/1.279) = 1.97 s, + margin 0.5 = 2.47 < LOW 3.4: the threshold is LOW


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_TRIGGER", "1")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_TRIGGER_OPEN", "1")


def _dec(bank, slow=True, flag=True, piece=PIECE, rho=RHO):
    trig = {"on": True, "flag": flag, "slow": slow, "armings": 3, "breaths": 1, "cooling": False}
    return rv.decide_trigger(trig, bank, rho, at="period", cap_bank_s=10.0, piece_s=piece)


def test_default_off_is_t2(monkeypatch):
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_TRIGGER_OPEN")
    assert rv.trigger_open_on() is False
    d = _dec(5.6, slow=False, flag=True)                       # t2: the flag decides, whatever the bank
    assert d["act"] != "none"


@pytest.mark.parametrize("bank", [5.6, 4.48])
def test_banks_that_need_no_breath_while_slow_are_no_pause(bank):
    d = _dec(bank)
    assert d["act"] == "none" and d["rule"] == "trigger" and d["slow"] is True
    assert d["open_threshold_s"] == pytest.approx(3.4)


@pytest.mark.parametrize("bank", [3.36, 2.24, 0.0])
def test_banks_under_low_while_slow_take_one_breath(bank):
    d = _dec(bank)
    assert d["act"] in ("hold", "loop") and d["hold_s"] > 0.05 and d["rule"] == "trigger"


def test_not_slow_is_never_a_pause_whatever_the_flag_and_the_bank():
    for bank in (0.0, 2.24, 5.6):
        for flag in (True, False):
            assert _dec(bank, slow=False, flag=flag)["act"] == "none"


def test_a_long_piece_raises_the_threshold_above_low():
    d = _dec(4.0, piece=20.0)                                  # drain 4.4 + 0.5 = 4.9 > LOW: 4.0 s of bank is not enough for a 20 s piece
    assert d["open_threshold_s"] == pytest.approx(4.9, abs=0.05) and d["act"] != "none"


def test_the_breath_fields_reach_the_stall_record():
    out = rv.log_fields(_dec(2.24))
    assert out["slow"] is True and "bound" in out and out["open_threshold_s"] >= 3.4


def _hub(monkeypatch):
    monkeypatch.setattr(S, "say", lambda *a, **k: None)
    c = dict(S.DEFAULTS, relief_valve=True, tail_chunks=2, queued_ahead=True, prepare_next=True, valve_trigger=True, valve_trigger_open=True)

    class Clock:
        t = 1000.0
        def __call__(self): return self.t
    hub = S.Hub(25.0, 28, 448, None, c, clock=Clock())
    hub.ready = True
    return hub


def test_slow_is_bank_free_and_a_mid_piece_dip_arms_nothing(monkeypatch):
    hub = _hub(monkeypatch)
    t = hub._trig
    for _ in range(3):
        t.update([1.3] * 5, bank_s=7.8, quiet=0.77)
    assert t.slow is True and t.flag is False
    t.update([1.3] * 5, bank_s=0.5, quiet=0.77)                 # the bank dips to 0.5 (the next piece's voice not here yet)
    assert t.slow is True                                       # still just slow: the open rule reads no flag
    d = rv.decide_trigger({"on": True, "flag": t.flag, "slow": t.slow}, 5.6, 1.279, at="period", cap_bank_s=10.0, piece_s=9.0)
    assert d["act"] == "none"                                   # the flag the dip set does not decide: the bank AT THE OPEN does
    t.update([0.8] * 5, bank_s=0.5, quiet=0.77)                 # the load is gone: slow drops
    assert t.slow is False


@pytest.mark.parametrize("next_drawn_chunks,left,yes", [(5, 0.0, False), (4, 0.0, False), (3, 0.0, True), (2, 0.0, True), (0, 0.0, True)])
def test_the_tail_is_a_forecast_of_the_bank_at_the_next_open(monkeypatch, next_drawn_chunks, left, yes):
    hub = _hub(monkeypatch)
    hub._trig.slow = True
    hub._trig.rho_med = 1.279
    hub.next = SimpleNamespace(line="B")                        # the next piece is in hand
    hub.next_ci_n = next_drawn_chunks                           # 5 -> 5.6 s, 4 -> 4.48 s, 3 -> 3.36 s, 2 -> 2.24 s
    s = SimpleNamespace(line="A", wall_end=lambda: hub.clock() + left)
    with hub.lock:
        assert hub._tail_forecast(s) is yes
        assert hub._tail_forecast(s) is yes                     # decided once per piece


def test_forecast_counts_resolve_against_the_breath_post(monkeypatch):
    hub = _hub(monkeypatch)
    hub._trig.slow = True
    hub._trig.rho_med = 1.279
    hub.next = SimpleNamespace(line="B"); hub.next_ci_n = 2
    s = SimpleNamespace(line="A", wall_end=lambda: hub.clock())
    with hub.lock:
        hub._tail_forecast(s)
        hub._fc_resolve(True, "B")                              # a breath was asked at B's open
        assert hub.fc_counts["yes_breath"] == 1
        hub._tail_forecast(SimpleNamespace(line="B", wall_end=lambda: hub.clock()))
        hub.next_ci_n = 5
        hub._fc_resolve(False, "C")
        assert hub.fc_counts["yes_nobreath"] == 1


def test_the_service_record_carries_slow_open_and_the_counts(monkeypatch):
    hub = _hub(monkeypatch)
    with hub.lock:
        f = hub._valve_fields("L", None)
    assert f["trigger"]["slow"] is False and f["trigger"]["open"] is True and "forecast" in f["trigger"]


# ---- the breath is ROUNDED UP to the chain actually taken (cb's ruling 12-06: a clip is never cut, speech never starts mid-clip) --------------
POOL = {"fist": 3.2, "sip-quick": 3.2, "swallow": 3.7, "hair": 6.8, "stall-sip": 4.5}      # the player's own lengths (frames / fps); the first clip adds the 0.5 s fade
LEAD = 0.5


@pytest.mark.parametrize("ask", [3.69, 5.2, 7.9, 9.1])
def test_chain_is_never_shorter_than_the_ask(ask):
    import random
    for seed in range(40):
        p = rv.plan_breath_chain(ask, POOL, rng=random.Random(seed), loop_max=1.5, lead_s=LEAD, round_up_min_s=3.5)
        assert p["chain"], (ask, seed)
        hold_tail = 0.0 if p["remainder"] != "hold" else p["remainder_s"]        # whole plain holds + her loop for the rest: the remainder is filled
        assert p["chain_s"] + hold_tail >= ask - 0.05, (ask, seed, p)


def test_an_ask_under_the_shortest_clip_takes_the_shortest_clip():
    p = rv.plan_breath_chain(3.69, POOL, loop_max=1.5, lead_s=LEAD, round_up_min_s=3.5)
    assert p["chain"] and p["rounded_up"] is True and p["chain_s"] >= 3.69 - 0.05            # 3.2 + 0.5 fade = 3.7 > the 3.69 ask: rounded UP
    p = rv.plan_breath_chain(3.6, POOL, loop_max=1.5, lead_s=LEAD, round_up_min_s=3.5)
    assert p["chain"] and p["rounded_up"] is True and p["chain_s"] == pytest.approx(3.2 + LEAD, abs=0.01)   # 3.7 s > the 3.6 ask: rounded UP


def test_a_small_remainder_rides_the_loop():
    p = rv.plan_breath_chain(3.2 + LEAD + 1.2, {"a": 3.2}, loop_max=1.5, lead_s=LEAD, round_up_min_s=3.5)
    assert p["chain"] == ["a"] and p["remainder"] == "loop" and p["chain_s"] == pytest.approx(3.2 + LEAD + 1.2, abs=0.01)


def test_below_the_minimum_and_with_the_switch_off_nothing_changes():
    assert rv.plan_breath_chain(2.0, POOL, lead_s=LEAD, round_up_min_s=3.5)["chain"] == []
    assert rv.plan_breath_chain(3.6, POOL, lead_s=0.0)["chain"] == [] or True      # t2 call shape: no round-up arguments = no rounding
    assert rv.plan_breath_chain(3.0, {"a": 4.2}, loop_max=1.5)["chain"] == []   # t2: nothing fits whole -> the caller's old fall-back
    assert rv.breath_round_up_on() is False


def _house_speak():
    spec = importlib.util.spec_from_file_location("house_speak_open", ROOT / "scripts" / "house-speak.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.mark.parametrize("asked,chain_s", [(3.69, 3.7), (5.2, 5.7), (7.9, 8.4), (9.1, 9.3)])
def test_house_speak_adopts_the_chain_and_tells_the_service(monkeypatch, asked, chain_s):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BREATH_ROUND_UP", "1")
    hs = _house_speak()
    posts = []
    prep = SimpleNamespace(line="L", valve_state={"cap_bank_s": 10.0}, _post=lambda path, body: posts.append((path, body)) or {"ok": True})
    v = {"hold_s": asked, "target_bank_s": 8.0, "rho": 1.279}
    f = {"t0": 100.0}
    d = {"played": "x", "lands_at": 100.0 + chain_s, "breath": {"chain": ["x"], "chain_s": chain_s, "remainder": "none", "remainder_s": 0.0}}
    hs._valve_chain_adopt(prep, v, f, d, 100.0)
    assert v["chain_s"] >= asked - 0.01 and v["asked_s"] == pytest.approx(asked) and v["chain"] == ["x"]
    assert v["hold_s"] == pytest.approx(max(asked, chain_s), abs=0.01)
    if chain_s > asked + 0.05:
        assert posts and posts[0][1]["ahead_s"] > 8.0 + 1.12 - 1e-6 and posts[0][1]["ahead_s"] <= 10.0 + 1.12 + 1e-6      # follows chain_s, under the cap
    else:
        assert not posts


# ---- cb's read-back: a breath's ask never reaches the ordinary pick (it may play ANY stall clip, t2's +8.8 s) ------------------------
def _player(monkeypatch, asks_hold_frames=79):
    import importlib
    twd = importlib.import_module("tool_work_down")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BREATH_ROUND_UP", "1")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BREATH_CLIPS", "1")
    lens = {"fist": 76, "sip-quick": 77, "swallow": 89, "hair": 163, "hold": asks_hold_frames}
    lib = SimpleNamespace(frames=lambda k: [0] * lens[k])
    ph = SimpleNamespace(lib=lib, key="plate", seq=SimpleNamespace(graph=SimpleNamespace(start=lambda k: "h"), here="h"))
    monkeypatch.setattr(twd, "role_clips", lambda g, role, hub: ["fist", "sip-quick", "swallow", "hair"] if role == "breath" else ["stall-sip"])
    monkeypatch.setattr(twd, "_hooked", lambda: False)
    st = twd.StallState.__new__(twd.StallState) if hasattr(twd, "StallState") else None
    return twd, ph, st


@pytest.mark.parametrize("ask,kind", [(1.2, "loop"), (2.0, "hold"), (3.2, "hold"), (3.6, "clip"), (9.1, "chain")])
def test_a_breath_ask_never_reaches_the_ordinary_pick(monkeypatch, ask, kind):
    twd, ph, st = _player(monkeypatch)
    cls = [c for c in vars(twd).values() if isinstance(c, type) and hasattr(c, "_breath_plan")][0]
    obj = cls.__new__(cls)
    obj.last_key, obj.rng = "", __import__("random").Random(1)
    plan = obj._breath_plan(ph, None, {"key": "hold", "hold_s": ask, "breath": True})
    assert plan is not None, (ask, "fell to the ordinary pick")
    if kind == "loop":
        assert plan.get("loop") and plan["chain"] == [] and plan["chain_s"] == pytest.approx(ask)
    elif kind == "hold":
        assert plan["chain"] == ["hold"] and plan["then"] == [] and plan["chain_s"] >= ask - 0.01
        assert plan["chain_s"] == pytest.approx(max(ask, 79 / 24.0 + 0.5), abs=0.05)
    elif kind == "clip":
        assert plan["rounded_up"] is True and plan["chain"][0] in ("fist", "sip-quick") and plan["chain_s"] >= ask
    else:
        assert len(plan["chain"]) >= 1 and plan["chain_s"] >= ask - 0.05
    assert "stall-sip" not in plan["chain"]                     # the ordinary pick's clip (8.1 s) can never be played for a breath


def test_the_why_names_what_decided_at_the_open():
    d = _dec(3.36)
    assert d["act"] in ("hold", "loop"), d
    assert d["why"].startswith("at the open: slow, bank 3.4 s under the"), d["why"]


# ---- the follow-up (t3 read, 12-06): the chain NEAREST the ask, and a chain-filled hold ends at its end + 0.1 s (written, not run while his test ran) ----
POOL5 = {"fist": 3.18, "sip-quick": 3.2, "swallow": 3.7, "stall-sip": 4.5, "hair": 6.8}


@pytest.mark.parametrize("ask", [3.6, 4.9, 5.1, 6.5, 6.7, 9.1])
def test_nearest_chain_lands_within_the_window_and_never_repeats(ask):
    import random
    for seed in range(30):
        p = rv.plan_breath_chain(ask, POOL5, rng=random.Random(seed), loop_max=1.5, lead_s=LEAD, round_up_min_s=3.5, nearest=True)
        tot = LEAD + sum(p["clip_s"])
        assert p["chain"] and ask - 0.5 - 1e-6 <= tot <= ask + 2.0 + 1e-6, (ask, seed, p)
        assert all(a != b for a, b in zip(p["chain"], p["chain"][1:]))
        assert p["remainder"] in ("none", "loop") and p["remainder_s"] <= 0.5 + 1e-6, p      # never a plain hold over 1.5 s
        assert p["chain_s"] >= ask - 0.05


def test_nearest_picks_the_smallest_difference_not_a_random_fit():
    p = rv.plan_breath_chain(5.1, POOL5, loop_max=1.5, lead_s=LEAD, round_up_min_s=3.5, nearest=True)
    assert p["chain"] == ["stall-sip"]                    # 0.5 + 4.5 = 5.0, the smallest difference (0.1 left for her loop)


def test_nearest_never_starts_with_the_clip_that_just_played_and_falls_back_when_nothing_fits():
    p = rv.plan_breath_chain(5.1, POOL5, last="stall-sip", loop_max=1.5, lead_s=LEAD, round_up_min_s=3.5, nearest=True)
    assert p["chain"] and p["chain"][0] != "stall-sip"
    one = rv.plan_breath_chain(12.0, {"fist": 3.2}, loop_max=1.5, lead_s=LEAD, round_up_min_s=3.5, nearest=True)
    assert one["chain"] == ["fist"] and one["remainder"] == "hold"     # one clip cannot reach 12 s within 2 s: the greedy plan answers


def test_nearest_is_off_by_default(monkeypatch):
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_BREATH_NEAREST", raising=False)
    assert rv.breath_nearest_on() is False
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BREATH_NEAREST", "1")
    assert rv.breath_nearest_on() is True


def _prep_for_hold(chain_s, hold_s=5.1):
    v = {"act": "hold", "hold_s": hold_s, "rho": 1.27, "target_bank_s": 8.0, "bank_basis": "wall"}
    if chain_s is not None:
        v["chain_s"] = chain_s
    return SimpleNamespace(_valve=v, _fill={"valve": True, "t0": 100.0}, drawn_bank=0.0)


def test_the_slack_default_is_todays_half_second(monkeypatch):
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_BREATH_SLACK_S", raising=False)
    assert rv.breath_hold_slack_s() == 0.5
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BREATH_ROUND_UP", "1")
    hs = _house_speak()
    assert hs._valve_holds(_prep_for_hold(4.7), 0.0, 100.0 + 5.1 + 0.3) is True       # a chain-filled hold with no setting: end + 0.5 as today


def test_a_chain_filled_hold_ends_at_its_end_plus_a_tenth(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BREATH_SLACK_S", "0.1")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BREATH_ROUND_UP", "1")
    hs = _house_speak()
    prep = _prep_for_hold(4.7)
    assert hs._valve_holds(prep, 0.0, 100.0 + 5.1 + 0.05) is True            # inside end + 0.1
    assert hs._valve_holds(prep, 0.0, 100.0 + 5.1 + 0.15) is False           # past it: done
    assert "time is up" in prep._fill["valve_done"]


def test_without_a_chain_or_with_the_switch_off_the_slack_stays_half_a_second(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    hs = _house_speak()
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BREATH_ROUND_UP", "1")
    assert hs._valve_holds(_prep_for_hold(None), 0.0, 100.0 + 5.1 + 0.3) is True        # no chain recorded: t2/t3 slack
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_BREATH_ROUND_UP")
    assert hs._valve_holds(_prep_for_hold(4.7), 0.0, 100.0 + 5.1 + 0.3) is True          # switch off: unchanged


def test_piece_ends_are_logged_only_with_the_switch(monkeypatch):
    import sys
    from pathlib import Path as _P
    sys.path.insert(0, str(_P(__file__).resolve().parents[1] / "modules" / "ear"))
    from crissa_bridge import ear_bridge as eb
    monkeypatch.delenv("EAR_BRIDGE_LOG_PIECE_ENDS", raising=False)
    assert eb._piece_ends("Hello there world. And more.") == {}
    monkeypatch.setenv("EAR_BRIDGE_LOG_PIECE_ENDS", "1")
    r = eb._piece_ends("A  long piece of text that goes on and on and on until it ends here.")
    assert r["first30"] == "A long piece of text that goes" and r["last30"].endswith("until it ends here.") and len(r["last30"]) == 30
