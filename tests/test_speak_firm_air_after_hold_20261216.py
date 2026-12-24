"""b30 HOUSE_SPEAK_FIRM_AIR_AFTER_HOLD (default on): a line that came out of a relief-valve hold or a stall pause keeps
HOUSE_SPEAK_FIRM_AIR_MARGIN_S (0.7 s) more silence ahead of her air stamp, so her first bytes reach the sound player
before the stamped time and the drawing is never re-scheduled under her. 0 = today. A fake hold: the line record as the
valve leaves it."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("hs_firm", ROOT / "scripts" / "house-speak.py")
HS = importlib.util.module_from_spec(spec)
spec.loader.exec_module(HS)
SRC = (ROOT / "scripts" / "house-speak.py").read_text()

HELD = {"relief_valve": {"act": "hold", "why": "the hold's time is up"}, "stall_pause_s": 6.823}   # 14:26:08 r47455-29-p12


def test_a_fake_hold_gets_the_margin_by_default():
    assert HS.firm_air_after_hold_on({}) is True
    assert HS.firm_air_margin_s(dict(HELD), env={}) == 0.7
    assert HS.firm_air_margin_s({"stall_pause_s": 2.1}, env={}) == 0.7                 # a stall pause without the valve
    assert HS.firm_air_margin_s({"relief_valve": {"act": "hold"}}, env={}) == 0.7


def test_a_line_with_no_hold_and_the_switch_off_are_today():
    assert HS.firm_air_margin_s({}, env={}) == 0.0
    assert HS.firm_air_margin_s({"relief_valve": {"act": "none"}}, env={}) == 0.0
    assert HS.firm_air_margin_s({"relief_valve": {"act": "loop"}}, env={}) == 0.0
    assert HS.firm_air_margin_s(dict(HELD), env={"HOUSE_SPEAK_FIRM_AIR_AFTER_HOLD": "0"}) == 0.0


def test_the_margin_is_read_and_bounded():
    assert HS.firm_air_margin_s(dict(HELD), env={"HOUSE_SPEAK_FIRM_AIR_MARGIN_S": "0.5"}) == 0.5
    assert HS.firm_air_margin_s(dict(HELD), env={"HOUSE_SPEAK_FIRM_AIR_MARGIN_S": "9"}) == 2.0
    assert HS.firm_air_margin_s(dict(HELD), env={"HOUSE_SPEAK_FIRM_AIR_MARGIN_S": "x"}) == 0.7


def test_the_floor_carries_the_margin_and_the_silence_is_written_before_the_stamp():
    # the floor (silence ahead of now, written at once into the pad) adds the margin; the air stamp is taken after it
    i_floor = SRC.index("announced_min_pad_s(later=_inreply(prep)) + _firm - (t_pad + lead_s - time.time())")
    i_pad = SRC.index("pad += b\"\\x00\" * (2 * int(sr * _aim))", i_floor)
    i_stamp = SRC.index("air_at = t_pad + lead_s + MOUTH_LATENCY_MS / 1000.0\n        _t_stamp", i_pad)
    i_sched = SRC.index("prep.schedule(air_at - sheet_lead_s())", i_stamp)
    assert i_floor < i_pad < i_stamp < i_sched


def test_the_floor_arithmetic_on_the_fake_hold():
    # the 14:26:08 line: the sink was 0.12 s dry at the floor (t_pad + lead_s - now = -0.12), the pad floor 0.24
    ahead_now = -0.12
    today = HS.ANNOUNCED_MIN_PAD_S - ahead_now
    firm = HS.ANNOUNCED_MIN_PAD_S + HS.firm_air_margin_s(dict(HELD), env={}) - ahead_now
    assert round(firm - today, 3) == 0.7 and firm >= 0.533 + today          # over the 0.533 s the air moved that line


def test_each_step_after_the_stamp_is_timed(monkeypatch):
    line = {}
    monkeypatch.setattr(HS, "_LINE", line)
    t = [100.0]
    monkeypatch.setattr(HS.time, "time", lambda: t[0])
    t[0] = 100.25
    HS._air_step("scheduled", 100.0)
    HS._air_step("announced", None)                     # no stamp: nothing, never raises
    assert line == {"air_steps": {"scheduled": 0.25}}
    assert "first_bytes_ahead_s" in SRC
