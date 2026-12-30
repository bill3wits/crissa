"""12-28: the calculator's business_days action (a date plus or minus Monday-to-Friday days, or a count of them; the holidays are passed in, the
calculation has no calendar of its own) and the month-end rule of date_add that it sits beside. Invented dates only."""
from __future__ import annotations

import datetime
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import calculate_call as C  # noqa: E402


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    monkeypatch.setenv("CRISSA_FILL_DATE_SUMS", "1")
    C.note_asker("bau", True)


def _run(**a):
    with C.business_days_offered():
        return C.run("calculate", a)


def test_add_business_days_skips_weekends_and_the_holidays_passed_in():
    r = _run(action="business_days", start_date="2027-03-04", add_business_days=5)          # a Thursday
    assert "2027-03-11" in r and "no days off were given" in r
    r = _run(action="business_days", start_date="2027-03-04", add_business_days=5, holidays=["2027-03-08"])
    assert "2027-03-12" in r and "2027-03-08" in r
    r = _run(action="business_days", start_date="2027-03-08", add_business_days=-1)         # a Monday back to the Friday
    assert "2027-03-05" in r
    assert "2027-03-06" in _run(action="business_days", start_date="2027-03-06", add_business_days=0)    # zero moves nothing


def test_count_business_days_between_two_dates_signed():
    assert _run(action="business_days", start_date="2027-03-01", end_date="2027-03-08").startswith("5 business days")
    assert _run(action="business_days", start_date="2027-03-01", end_date="2027-03-08", holidays=["2027-03-03", "2027-03-06"]).startswith("4 business days")
    assert _run(action="business_days", start_date="2027-03-08", end_date="2027-03-01").startswith("-5 business days")
    assert _run(action="business_days", start_date="2027-03-01", end_date="2027-03-01").startswith("0 business days")


def test_bad_input_is_said_not_guessed():
    assert "ISO date" in _run(action="business_days", start_date="March 4", add_business_days=2)
    assert "ISO date" in _run(action="business_days", start_date="2027-03-04", add_business_days=2, holidays=["Christmas"])
    assert "larger than" in _run(action="business_days", start_date="2027-03-04", add_business_days=10 ** 6)


def test_the_tool_description_says_it_has_no_calendar_and_names_no_kind_of_deal():
    d = C.loop_tools()[0]["function"]
    text = d["description"] + str(d["parameters"]["properties"])
    assert "business_days" in d["parameters"]["properties"]["action"]["enum"]
    assert "no calendar of its own" in d["description"] and "holidays" in d["parameters"]["properties"]
    assert "business_days" in C.BUSINESS_ACTIONS and text


def test_not_offered_when_the_date_switch_is_off(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_DATE_SUMS", "0")
    assert "business_days" not in C.loop_tools()[0]["function"]["parameters"]["properties"]["action"]["enum"]
    assert "action must be" in _run(action="business_days", start_date="2027-03-04", add_business_days=1)


def test_months_are_added_with_the_month_end_rule_stated_in_the_description():
    assert "2027-02-28" in _run(action="date_add", start_date="2027-01-31", add_months=1)
    assert "2028-02-29" in _run(action="date_add", start_date="2028-01-31", add_months=1)         # a leap year
    assert "2027-03-31" in _run(action="date_add", start_date="2027-01-31", add_months=2)
    assert "last day" in C.tools()[0]["function"]["description"]
