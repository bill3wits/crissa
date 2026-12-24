"""b30 12-21: a bare calculate result that reads as a round figure at two decimals states the fact; the threshold sentence on the tool."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import calculate_call as C  # noqa: E402
sys.path.insert(0, str(Path(__file__).parent))
from test_live_run_2_20261214 import rig, _later, _review  # noqa: E402,F401


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    monkeypatch.delenv("CRISSA_CALC_ROUND_FACT", raising=False)
    monkeypatch.delenv("CRISSA_CALC_THRESHOLD_HINT", raising=False)
    monkeypatch.setattr(C, "_is_user", lambda: True)


def run(**a):
    return C.run("calculate", a)


DSCR = "552800 / 461049.04"


def test_below_fact_for_the_pacific_palms_dscr():
    out = run(action="expr", expression=DSCR)
    assert out == ("Result: 1.199005 (exact: 1.19900477398) | this is 1.199, which is BELOW 1.20 by 0.001; "
                   "it does not reach 1.20")


def test_above_fact():
    out = run(action="expr", expression="1.2004")
    assert out.endswith("| this is 1.2004, which is ABOVE 1.20 by 0.0004; it is past 1.20"), out


def test_edges_no_fact_for_a_clear_two_decimal_reading_or_float_noise():
    assert " | " not in run(action="expr", expression="1.24")
    assert " | " not in run(action="expr", expression="1.35")
    assert " | " not in run(action="expr", expression="1.199999999")  # gap under 1e-6 = the same number
    assert " | " not in run(action="expr", expression="0.1 + 0.2")
    assert " | " not in run(action="expr", expression="1.2")


def test_below_fact_for_a_point_eight():
    assert "BELOW 0.80 by 0.0004" in run(action="expr", expression="0.7996")


def test_threshold_passed_gives_only_the_existing_verdict():
    out = run(action="expr", expression=DSCR, threshold=1.2, label="DSCR")
    assert "BELOW the 1.200 minimum by 0.001" in out
    assert "this is" not in out and "it does not reach" not in out


def test_switch_zero_is_todays_text(monkeypatch):
    monkeypatch.setenv("CRISSA_CALC_ROUND_FACT", "0")
    assert run(action="expr", expression=DSCR) == "Result: 1.199005 (exact: 1.19900477398)"


def test_percent_action_irr():
    # an IRR a hair under 5.00 % reads 5.00 at two decimals
    r = C._round_fact(4.9996, "%")
    assert r == "this is 4.999%, which is BELOW 5.00% by 0.0004%; it does not reach 5.00%"
    out = run(action="cap_rate", noi=552800, value=9600000)  # 5.7583 %: no fact
    assert "this is" not in out


def test_cap_rate_dscr_without_threshold_carries_fact():
    out = run(action="cap_rate", noi=552800, annual_debt_service=461049.04, cap_rate_pct=5.76)
    assert "DSCR: 1.199x" in out and "BELOW 1.20x by 0.001x" in out


def test_description_hint_on_and_off(monkeypatch):
    base = C.TOOL["function"]["parameters"]["properties"]["threshold"]["description"]
    on = C.tools()[0]["function"]["parameters"]["properties"]["threshold"]["description"]
    assert on == base + C.THRESHOLD_HINT
    assert C.THRESHOLD_HINT.strip() == ("Pass it whenever the result will be judged against a minimum or maximum that a "
                                        "document states: the result then says above or below exactly.")
    monkeypatch.setenv("CRISSA_CALC_THRESHOLD_HINT", "0")
    off = C.tools()[0]
    assert off["function"]["parameters"]["properties"]["threshold"]["description"] == base
    assert off == C.TOOL


def test_schema_still_valid_with_hint():
    t = C.tools()[0]
    assert t["function"]["name"] == "calculate"
    props = t["function"]["parameters"]["properties"]
    assert props["threshold"]["type"] == "number" and t["function"]["parameters"]["required"] == ["action"]
    assert C.TOOL["function"]["parameters"]["properties"]["threshold"]["description"] == \
        props["threshold"]["description"].replace(C.THRESHOLD_HINT, "")


def test_the_review_rerun_gets_the_plain_text():
    from crissa_bridge import review_call
    out = review_call.rerun({"action": "expr", "expression": DSCR})
    assert out == "Result: 1.199005 (exact: 1.19900477398)"
    assert C.round_fact_on() is True   # and the flag is put back


def test_the_ledger_records_the_line_as_said_and_the_review_rerun_matches_the_plain_part():
    from crissa_bridge import review_ledger, review_call
    args = {"action": "cap_rate", "noi": 552800, "annual_debt_service": 461049.04, "equity_invested": 3360000, "value": 9600000}
    live = C.run("calculate", args)
    assert "this is 1.199x" in live
    review_ledger.note_calc(args, live)
    rec = [e for e in review_ledger.EVENTS if e.get("kind") == "calc"][-1]["result"]
    assert rec == live                                      # recorded as said, like a threshold verdict
    assert review_call.rerun(args) == C.strip_round_fact(live)


def _fact_calc(rig, monkeypatch, switch):
    """the fixture's DSCR calculation, now made without a threshold (as the brain sometimes does), recorded as the tool said it"""
    import json
    monkeypatch.setenv("CRISSA_CALC_ROUND_FACT", switch)
    args = {"action": "expr", "expression": "552800/461049.04", "label": "DSCR"}
    res = C.run("calculate", args)
    rec = json.loads(rig["path"].read_text())
    for c in rec["calcs"]:
        if c["args"].get("expression") == "552800/461049.04":
            c["args"], c["result"] = args, res
    rig["path"].write_text(json.dumps(rec))
    return res


def test_a_fill_that_repeats_the_gap_after_a_fact_line_calculation_traces_clean(rig, monkeypatch):
    res = _fact_calc(rig, monkeypatch, "1")
    assert "BELOW 1.20 by 0.001" in res
    _later(rig)
    out, d = _review(rig)
    assert d["verdict"] == "CHECKED", (d["flags"], out)


def test_the_same_with_the_switch_off_behaves_as_today(rig, monkeypatch):
    res = _fact_calc(rig, monkeypatch, "0")
    assert res == "Result: 1.199005 (exact: 1.19900477398)"
    _later(rig)
    out, d = _review(rig)
    assert d["verdict"] == "FAILED" and any("0.001" in f for f in d["flags"]), d["flags"]


def test_the_rerun_check_passes_on_a_fact_line_calculation(rig, monkeypatch):
    _fact_calc(rig, monkeypatch, "1")
    _later(rig)
    out, d = _review(rig)
    assert not any("does not re-run" in f for f in d["flags"]), d["flags"]


def test_strip_keeps_a_following_warning_and_other_text():
    t = "IRR 4.9996% | this is 4.999%, which is BELOW 5.00% by 0.0004%; it does not reach 5.00% — Warning: signs"
    assert C.strip_round_fact(t) == "IRR 4.9996% — Warning: signs"
