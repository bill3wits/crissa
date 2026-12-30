"""12-26 (build 31 wave 11, S53). THE FIX LINE OF A HELD ROW NAMES THE CLAUSE IN FORCE FIRST.
The stored rehearsals srq3 / srq6 (the lease's renewal row): the checker held the row NO QUOTE with where = the clause the First Amendment replaced
(lease clause 3.3, line 45), and its fix line named the old clause first and the later one after an 'or ... a later document that names it'; the
fix round quoted the deleted window. ONE new switch CRISSA_REVIEW_FIX_LINE_IN_FORCE (0 | report | 1; code default and shipped value report):
report = every reason and fix line is exactly as at 0 and the record carries what the mended line would be; 1 = the clause in force first.
Invented text only; the standing is the later-effect answers the job's brain gave (a pair judged 'sets'), never a word of a document."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_later_effect_20261225 as LE  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import review_call  # noqa: E402

SW = "CRISSA_REVIEW_FIX_LINE_IN_FORCE"
NO_WORDS = "Meets. Clause 3.1 gives an initial term of three years."
JUDGED = LE.JUDGED


def _go(home, monkeypatch, mode, judged=JUDGED, finding=NO_WORDS):
    if mode is None:
        monkeypatch.delenv(SW, raising=False)
    else:
        monkeypatch.setenv(SW, mode)
    rec, draft = LE._rec(home, monkeypatch, finding, judged, le_mode="1")
    return LE._check(home, rec, draft)


def _fix(res):
    return next(x for x in res["fixes"] if x.startswith("finding_3"))


def _why(res):
    return next(w for w in res["why"] if w["field"] == "finding_3")


def test_the_switch_ships_report():
    assert review_call.fix_line_in_force_mode({}) == "report"
    assert review_call.fix_line_in_force_mode({SW: "1"}) == "1"
    assert review_call.fix_line_in_force_mode({SW: "0"}) == "0"
    assert review_call.fix_line_in_force_mode({SW: "zzz"}) == "report"


def test_at_report_and_at_zero_every_reason_and_fix_line_is_the_old_one_to_the_character(home, monkeypatch):
    z = _go(home, monkeypatch, "0")
    r = _go(home, monkeypatch, "report")
    assert _fix(z).split("(", 1)[1].startswith("lease.docx, ") and "a later document that names it" in _fix(z)     # today: the old clause first
    strip = lambda res: json.dumps({k: v for k, v in res.items() if k != "fix_line_in_force_would"}, sort_keys=True, default=str)  # noqa: E731
    assert strip(z) == strip(r)
    assert "fix_line_in_force_would" not in z
    w = r["fix_line_in_force_would"]
    assert [x["field"] for x in w] == ["finding_3"]
    assert w[0]["old_fix"] == _fix(z) and w[0]["old_says"] == _why(z)["says"] and w[0]["old_where"] == _why(z)["where"]
    assert w[0]["new_fix"] != w[0]["old_fix"] and w[0]["new_where"].startswith("amend.docx, ")


def test_armed_the_fix_line_names_the_clause_in_force_first_and_says_it_is_the_later_text_and_claims_no_change(home, monkeypatch):
    res = _go(home, monkeypatch, "1")
    fix = _fix(res)
    assert fix.index("clause 1 of amend.docx") < fix.index("clause 3.1"), fix
    assert "the later text that sets this subject" in fix and "clause 3.1 of lease.docx" in fix and "is the earlier text" in fix, fix
    assert "changes" not in fix.split("letter for letter;", 1)[1].split("then what they mean")[0], fix
    assert "a later document that names it" not in fix, fix
    why = _why(res)
    assert why["where"].startswith("amend.docx, "), why
    assert why["where"].index("amend.docx") < why["where"].index("lease.docx") and "the earlier text: lease.docx" in why["where"], why
    assert "the later text that sets this subject; clause 3.1 of lease.docx" in why["says"] and "change" not in why["says"] + why["where"], why
    assert [w["field"] for w in res["fix_line_in_force_would"]] == ["finding_3"]


def test_armed_a_pair_the_brain_judged_only_reports_is_not_named(home, monkeypatch):
    res = _go(home, monkeypatch, "1", judged=[LE._j("amend.docx", "1", "reports"), LE._j("letter.txt", "1", "reports")])
    z = _go(home, monkeypatch, "0", judged=[LE._j("amend.docx", "1", "reports"), LE._j("letter.txt", "1", "reports")])
    assert json.dumps(res["fixes"]) == json.dumps(z["fixes"]) and "fix_line_in_force_would" not in res


def test_armed_no_standing_known_the_line_is_unchanged(home, monkeypatch):
    for judged in (None, []):
        a = _go(home, monkeypatch, "1", judged=judged)
        b = _go(home, monkeypatch, "0", judged=judged)
        assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def test_armed_a_row_with_the_clause_in_force_quoted_is_not_held_and_nothing_is_recorded(home, monkeypatch):
    res = _go(home, monkeypatch, "1", finding=LE.Q_AMEND)
    assert res["flags"] == [] and "fix_line_in_force_would" not in res


def test_the_review_record_carries_the_would_be_line_at_report_and_nothing_at_zero(home, monkeypatch):
    for mode, kept in (("report", True), ("1", True), ("0", False)):
        monkeypatch.setenv(SW, mode)
        rec, draft = LE._rec(home, monkeypatch, NO_WORDS, JUDGED, le_mode="1")
        review_call.record_path(draft).write_text(json.dumps(rec), encoding="utf-8")
        review_call.run("review_deliverable", {"deliverable": draft.name}, roots=[home / "documents", home])
        saved = json.loads(review_call.record_path(draft).read_text())
        assert ("fix_line_in_force_would" in saved) is kept, mode
        if kept:
            e = saved["fix_line_in_force_would"][0]
            assert e["field"] == "finding_3" and e["later"] == [{"file": "amend.docx", "clause": "1", "place": e["later"][0]["place"]}]
            assert "words of clause 1 of amend.docx" in e["new_fix"] and "a later document that names it" in e["old_fix"]
