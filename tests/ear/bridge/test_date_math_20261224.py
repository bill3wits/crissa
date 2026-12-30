"""24 Dec (build 31, wave 10, S3 date-math): a date or a length of time the row needs is worked as a date, and the checker looks at it.

The fault (hand grading of the CHECKED law lists, cause B): no lease list gave the last day for the renewal notice, six runs held no
date calculation, one wrote '28 months remain' where about 19 and a half did (year numbers subtracted). The calculator knew only
date_diff (days). Now, behind CRISSA_FILL_DATE_SUMS (code default 0): date_add / date_between / weekday / working_day, the sums ask names
them, and the sums and fill asks carry ONE line 'Date of this review'. And, behind CRISSA_REVIEW_DATE_TRACE (report): a count of months or
days, or a date, in a finding must trace to a date calculation, a document, or the review date.
Invented figures and dates only. No network, no brain (a fake brain records the asks)."""
from __future__ import annotations

import datetime
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_job_chain_20261216 as JC  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from crissa_bridge import calculate_call as C, helpers_call, job_queue, local_docs, review_call, review_dates, template_fill  # noqa: E402

GOLDEN = ROOT / "tests" / "fixtures" / "date_math_asks_base_20261224.json"
D = datetime.date


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    for k in ("CRISSA_FILL_DATE_SUMS", "CRISSA_REVIEW_DATE_TRACE", "CRISSA_REVIEW_DATE"):
        monkeypatch.delenv(k, raising=False)
    for m in (C, local_docs, template_fill, review_call):
        m.note_asker("bau", True)


def _on(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_DATE_SUMS", "1")


# ------------------------------------------------------------------ the calculator
def test_the_time_left_is_whole_months_then_days_not_year_numbers(monkeypatch):
    _on(monkeypatch)
    r = C.run("calculate", {"action": "date_between", "start_date": "2026-12-14", "end_date": "2028-07-31"})
    assert "19 months and 17 days after 14 December 2026" in r and "595 days" in r, r      # the stored lease run said 28 months
    assert "2026-12-14" in r and "2028-07-31" in r                                           # its inputs ride in the result
    assert C.calc_date_between(start_date="2026-12-14", end_date="2028-07-31")["months"] == 19


def test_between_counts_whole_months_with_the_month_end_rule_and_runs_backwards(monkeypatch):
    _on(monkeypatch)
    f = C.calc_date_between
    assert (f(start_date="2027-01-31", end_date="2027-02-28")["months"], f(start_date="2027-01-31", end_date="2027-02-28")["days"]) == (1, 0)
    assert (f(start_date="2027-01-31", end_date="2027-03-30")["months"], f(start_date="2027-01-31", end_date="2027-03-30")["days"]) == (1, 30)
    assert f(start_date="2026-12-14", end_date="2026-12-14")["months"] == 0
    back = f(start_date="2028-07-31", end_date="2026-12-14")
    assert back["before"] and (back["months"], back["days"]) == (19, 17)
    assert "before" in C.run("calculate", {"action": "date_between", "start_date": "2028-07-31", "end_date": "2026-12-14"})


@pytest.mark.parametrize("start,y,m,d,want", [
    ("2026-12-14", 0, 12, 0, "2027-12-14"),
    ("2027-01-31", 0, 1, 0, "2027-02-28"),            # the month-end rule: the target month's last day
    ("2028-01-31", 0, 1, 0, "2028-02-29"),            # a leap year
    ("2028-02-29", 1, 0, 0, "2029-02-28"),
    ("2026-12-31", 0, 2, 0, "2027-02-28"),
    ("2026-12-14", 0, -12, 0, "2025-12-14"),
    ("2026-12-14", 1, 7, -14, "2028-06-30"),          # years and months first, then the days
    ("2027-07-31", 0, 0, 1, "2027-08-01"),
    ("2026-03-31", 0, -1, 0, "2026-02-28"),
])
def test_date_add(start, y, m, d, want, monkeypatch):
    _on(monkeypatch)
    assert C.calc_date_add(start_date=start, add_years=y, add_months=m, add_days=d)["result"].isoformat() == want
    res = C.run("calculate", {"action": "date_add", "start_date": start, "add_years": y, "add_months": m, "add_days": d})
    assert want in res and start in res, res           # the inputs and the answer, both in the line the trace reads


def test_the_month_end_rule_is_said_only_when_it_was_used(monkeypatch):
    _on(monkeypatch)
    clipped = C.run("calculate", {"action": "date_add", "start_date": "2027-01-31", "add_months": 1})
    plain = C.run("calculate", {"action": "date_add", "start_date": "2026-12-14", "add_months": 12})
    assert "Month-end rule" in clipped and "Month-end rule" not in plain


def test_the_weekday_and_the_working_day_roll(monkeypatch):
    _on(monkeypatch)
    assert "is a Saturday" in C.run("calculate", {"action": "weekday", "start_date": "2027-07-31"})
    nxt = C.run("calculate", {"action": "working_day", "start_date": "2027-07-31"})
    assert "2 August 2027 (2027-08-02, Monday)" in nxt and "holidays are not known" in nxt, nxt
    prev = C.run("calculate", {"action": "working_day", "start_date": "2027-07-31", "direction": "previous"})
    assert "30 July 2027 (2027-07-30, Friday)" in prev
    same = C.run("calculate", {"action": "working_day", "start_date": "2027-08-02"})
    assert "already a Monday-to-Friday day" in same and "(2027-08-02, Monday)" in same
    assert "Sunday" in C.run("calculate", {"action": "weekday", "start_date": "2028-01-02"})


def test_bad_input_is_a_plain_stop_not_a_guess(monkeypatch):
    _on(monkeypatch)
    for a in ({"action": "date_add", "start_date": "31 July 2027", "add_months": 1},
              {"action": "date_add", "start_date": "2027-07-31", "add_months": 1.5},
              {"action": "date_between", "start_date": "2027-02-30", "end_date": "2027-03-01"},
              {"action": "working_day", "start_date": "2027-07-31", "direction": "sideways"},
              {"action": "date_add", "start_date": "2027-07-31", "add_years": 99999}):
        r = C.run("calculate", a)
        assert r.startswith("calculate stopped"), (a, r)


def test_switch_0_the_calculator_is_as_before(monkeypatch):
    r = C.run("calculate", {"action": "weekday", "start_date": "2027-07-31"})
    assert r.startswith("calculate: action must be") and "weekday" not in r
    en = C.tools()[0]["function"]["parameters"]["properties"]["action"]["enum"]
    assert list(en) == list(C.ACTIONS) and not set(C.DATE_ACTIONS) & set(en)
    props = C.tools()[0]["function"]["parameters"]["properties"]
    assert "add_months" not in props and "direction" not in props
    assert "date_add" not in C.tools()[0]["function"]["description"]
    assert C.run("calculate", {"action": "date_diff", "start_date": "2026-12-14", "end_date": "2028-07-31"}).startswith("2026-12-14 to 2028-07-31: 595 days")


def test_switch_1_the_tool_names_the_date_actions(monkeypatch):
    _on(monkeypatch)
    t = C.tools()[0]["function"]
    assert set(C.DATE_ACTIONS) <= set(t["parameters"]["properties"]["action"]["enum"])
    assert {"add_months", "add_years", "direction"} <= set(t["parameters"]["properties"])
    assert "date_between" in t["description"] and t["description"].endswith("Works only for the identified User.")
    assert C.TOOL["function"]["description"].count("date_between") == 0     # the module's own table is not edited in place


def test_a_guest_gets_no_date_calculation(monkeypatch):
    _on(monkeypatch)
    C.note_asker("guest", False)
    assert "only for the person who is identified" in C.run("calculate", {"action": "weekday", "start_date": "2027-07-31"})


# ------------------------------------------------------------------ the review date and the asks
def test_the_review_date_is_one_function(monkeypatch):
    assert review_dates.review_date() == datetime.date.today()
    monkeypatch.setenv("CRISSA_REVIEW_DATE", "2026-12-14")
    assert review_dates.review_date() == D(2026, 12, 14)
    assert review_dates.review_date_line() == "Date of this review: 14 December 2026 (2026-12-14, Monday)"
    monkeypatch.setenv("CRISSA_REVIEW_DATE", "not a date")
    assert review_dates.review_date() == datetime.date.today()


def test_ask_text_is_the_old_text_with_the_switch_off(monkeypatch):
    from crissa_bridge import job_chain
    assert job_chain._sums_system() == job_chain.SUMS_SYSTEM and job_chain._date_ask_line() == ""
    _on(monkeypatch)
    monkeypatch.setenv("CRISSA_REVIEW_DATE", "2026-12-14")
    assert job_chain._sums_system().startswith(job_chain.SUMS_SYSTEM) and "date_between" in job_chain._sums_system()
    assert job_chain._date_ask_line() == "\n\nDate of this review: 14 December 2026 (2026-12-14, Monday)"


def _capture(monkeypatch, tmp_path):
    """Drive the finance-shaped chain of test_job_chain with a brain that records every ask; {label: (system, user)} of the sums and fill."""
    got: dict = {}
    base = JC._brain()

    def ask(messages, *, timeout, max_tokens):
        s, u = messages[0]["content"], messages[1]["content"]
        got.setdefault("sums" if s.startswith("You prepare the calculations") else "fill" if s.startswith("You fill") else "other", []).append([s, u])
        return base(messages, timeout=timeout, max_tokens=max_tokens)
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    return got


def test_the_finance_fill_asks_are_byte_for_byte_what_they_were_with_the_switch_off(jc, monkeypatch, tmp_path):
    got = _capture(monkeypatch, tmp_path)
    JC._run(JC._args())
    assert got["sums"] and got["fill"]
    now = {"sums": got["sums"], "fill": got["fill"]}
    gold = json.loads(GOLDEN.read_text())
    assert now == gold, "an ask changed with CRISSA_FILL_DATE_SUMS=0"


def test_with_the_switch_on_the_asks_carry_the_date_line_and_the_actions(jc, monkeypatch, tmp_path):
    _on(monkeypatch)
    monkeypatch.setenv("CRISSA_REVIEW_DATE", "2026-12-14")
    got = _capture(monkeypatch, tmp_path)
    JC._run(JC._args())
    gold = json.loads(GOLDEN.read_text())
    line = "Date of this review: 14 December 2026 (2026-12-14, Monday)"
    for kind in ("sums", "fill"):
        assert len(got[kind]) == len(gold[kind])
        for (s, u), (gs, gu) in zip(got[kind], gold[kind]):
            assert line in u and u.count(line) == 1 and u.startswith(gu.split("\n\n")[0][:20])
    assert all("date_between" in s and s.startswith(gs) for (s, _u), (gs, _gu) in zip(got["sums"], gold["sums"]))
    assert all(s == gs for (s, _u), (gs, _gu) in zip(got["fill"], gold["fill"]))        # the fill's own system text does not move
    grow = {k: [len(u) - len(gu) for (_s, u), (_gs, gu) in zip(got[k], gold[k])] for k in ("sums", "fill")}
    assert all(0 < g < 90 for g in grow["fill"] + grow["sums"]), grow                    # the user text grows by the one line


# ------------------------------------------------------------------ the checker
LEASE = {"file": "01_lease_invented.docx", "place": "page 1", "form": False, "ocr": False,
         "text": "Term. The term ends on 31 July 2028. Renewal notice must be given not less than twelve (12) months before the end. "
                 "Estoppel: within ten (10) days. Letter dated 9 December 2026."}
FORM = {"file": "checklist.xlsx", "place": "Sheet1!A1", "form": True, "ocr": False, "text": "Term remaining 36 months 1 January 2030"}


def _dcalc(action, result, **args):
    return {"args": dict(args, action=action), "result": result}


def _trace(fields, calcs=(), units=(LEASE, FORM), today=D(2026, 12, 14)):
    rows = [{"status": "OK"} for _ in calcs]
    return review_dates.date_trace([{"name": n, "value": v} for n, v in fields], list(calcs), rows, list(units), today=today)


def test_28_months_from_year_numbers_is_named():
    hits = _trace([("term_remaining", "28 months of the term remain.")],
                  [_dcalc("expr", "Result: 28", expression="(2028 - 2026) * 12 + (7 - 12) + 9")])
    assert [h["says"] for h in hits] == ["28 months"] and "date_between" in hits[0]["fix"]


def test_the_right_count_traces_to_the_date_calculation():
    c = _dcalc("date_between", "31 July 2028 (2028-07-31, Monday) is 19 months and 17 days after 14 December 2026 (2026-12-14, Monday) ...",
               start_date="2026-12-14", end_date="2028-07-31")
    assert _trace([("term_remaining", "About 19 months and 17 days remain.")], [c]) == []
    assert _trace([("term_remaining", "About 19 months remain.")], [c]) == []
    assert [h["says"] for h in _trace([("term_remaining", "About 20 months remain.")], [c])] == ["20 months"]
    failed = review_dates.date_trace([{"name": "t", "value": "19 months remain"}], [c], [{"status": "FAIL"}], [LEASE], today=D(2026, 12, 14))
    assert len(failed) == 1                                   # a calculation the checker could not re-run proves nothing


def test_a_count_a_document_states_traces_as_it_does_today():
    assert _trace([("estoppel", "The lease allows ten (10) days."), ("notice", "12 months before the end")]) == []
    assert [h["says"] for h in _trace([("estoppel", "The lease allows 10 business days.")])] == []   # a document states 10 days
    assert [h["says"] for h in _trace([("estoppel", "The lease allows 15 days.")])] == ["15 days"]


def test_the_form_s_own_text_is_no_source():
    assert [h["says"] for h in _trace([("term", "36 months")])] == ["36 months"]


def test_a_date_traces_to_a_document_a_calculation_or_the_review_date():
    last = _dcalc("date_add", "31 July 2027 (2027-07-31, Saturday)", start_date="2028-07-31", add_months=-12)
    assert _trace([("term", "ends on 31 July 2028; the letter of 9 December 2026; review of 14 December 2026")]) == []
    assert _trace([("term", "ends July 31, 2028 and 2028-07-31")]) == []                      # other written forms of the same date
    assert [h["says"] for h in _trace([("notice", "last day is 31 July 2027")])] == ["31 July 2027"]
    assert _trace([("notice", "last day is 31 July 2027")], [last]) == []
    assert [h["says"] for h in _trace([("notice", "ends 1 January 2030")])] == ["1 January 2030"]      # the form's own date


def test_nothing_to_read_means_nothing_named():
    assert review_dates.date_trace([{"name": "a", "value": "28 months"}], [], [], [FORM], today=D(2026, 12, 14)) == []
    assert _trace([("a", "Not stated"), ("b", "$1,000,000 per year")]) == []


def test_reading_dates_and_counts():
    assert review_dates.dates_in("1st March 2027, Sept 3, 2027, 2027-13-45, 31 June 2027, the year 2028") == {D(2027, 3, 1), D(2027, 9, 3)}
    assert [(n, u) for n, u, _w in review_dates.counts_in("ten (10) days; 6 calendar months; 1.5 years; 12-month term; 2027-07-31")] == [
        (10.0, "day"), (6.0, "month"), (1.5, "year"), (12.0, "month")]


def test_the_trace_mode_reader(monkeypatch):
    assert review_dates.trace_mode() == "report"
    for v, want in (("1", "1"), ("on", "1"), ("0", "0"), ("off", "0"), ("report", "report"), ("", "report")):
        monkeypatch.setenv("CRISSA_REVIEW_DATE_TRACE", v)
        assert review_dates.trace_mode() == want, v


# ------------------------------------------------------------------ the review, end to end
def _check(tmp_path, value, calcs=()):
    (tmp_path / "d.txt").write_text("x")
    rec = {"calcs": list(calcs), "fields": [{"name": "term_remaining", "value": value}], "reads": []}
    return review_call.check(rec, tmp_path / "d.txt", units=[LEASE])


def test_the_record_names_it_and_holds_nothing_in_report_mode(tmp_path):
    r = _check(tmp_path, "28 months of the term remain")
    assert r["date_trace_would"] == [{"field": "term_remaining", "says": "28 months"}]
    assert not [f for f in r["flags"] if "DATE NOT TRACED" in f]


def test_mode_1_flags_it_and_names_the_cure(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_DATE_TRACE", "1")
    r = _check(tmp_path, "28 months of the term remain")
    assert [f for f in r["flags"] if "DATE NOT TRACED" in f] and any("date_between" in x for x in r["fixes"])


def test_mode_0_is_off(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_DATE_TRACE", "0")
    r = _check(tmp_path, "28 months of the term remain")
    assert not r["date_trace_would"] and not [f for f in r["flags"] if "DATE NOT TRACED" in f]


def test_a_real_date_calculation_clears_the_count_through_the_whole_check(tmp_path, monkeypatch):
    _on(monkeypatch)
    args = {"action": "date_between", "start_date": "2026-12-14", "end_date": "2028-07-31"}
    c = {"args": args, "result": review_call.rerun(args)}
    r = _check(tmp_path, "19 months and 17 days of the term remain", [c])
    assert r["date_trace_would"] == [] and r["calcs"][0]["status"] == "OK", r["calcs"]


# ------------------------------------------------------------------ what the replay on the stored records showed
def test_a_clock_time_is_no_count():
    assert review_dates.counts_in("Support hours are 07:00 to 19:00 business days; see 3/12 days") == []


def test_words_a_tracked_change_struck_are_still_a_documents_words():
    fields = [{"name": "change_10", "value": "shortened from five (5) years to two (2) years"}]
    now = review_dates.date_trace(fields, [], [], [LEASE], today=D(2026, 12, 14))
    assert [h["says"] for h in now] == ["5 years", "2 years"]
    asked = []
    before = {"nda.docx": "The period is five (5) years. Signed 3 March 2025. two (2) years"}
    got = review_dates.date_trace(fields, [], [], [LEASE], today=D(2026, 12, 14), originals=lambda: asked.append(1) or before)
    assert got == [] and asked == [1]
    clean = review_dates.date_trace([{"name": "a", "value": "ten (10) days"}], [], [], [LEASE], today=D(2026, 12, 14),
                                    originals=lambda: asked.append(2) or before)
    assert clean == [] and asked == [1]                       # asked for only when something would be named
