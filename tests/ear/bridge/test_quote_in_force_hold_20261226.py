"""12-26 (build 31 S64). THE CHECKER'S HOLD ON A QUOTATION OF REPLACED TEXT (CRISSA_REVIEW_QUOTE_IN_FORCE; ships 'report'; no new switch).
Invented text only, copied from the stored lease matter (qf / cwd / dra / pjr rounds of 12-26); no brain, no port, no rehearsal folder read.

THE FAULT (stored replays, share RESULT-20261226-b31-quote-in-force-hold.md): in_force_hit named a row when EVERY quotation it proved stood in a clause
that a later 'sets' clause NAMES BY NUMBER. A later clause that names a clause to keep it ('Section 5.4 ... continues to apply'), or to change one
part of it ('the address for notices in Section 22.1 is replaced') leaves the other words in force: 7 rows of the qf first lists named that were fine
(row 14 six times, row 7 once). And a definition a later clause restates under its own number ('"Base Year" means calendar year 2026', which names
5.4 and not 1.8) was never named at all: 1 row missed.
THE MEND: a quotation is REPLACED text only when what is written proves it: (a) the later clause RESTATES it (a run of four words or more of the
quoted words, and the quoted words as a whole are not carried over unchanged), or (b) the later clause names the clause by number and carries its own
heading (the first sentence of a clause that has more after it): the clause as a whole is being dealt with. A row that quotes any clause not so proved
is a row that quotes text in force, and is not named. Only later clauses the job's brain judged 'sets' (later_effect.admits) stand."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_fix_sources_20261224 as FS  # noqa: E402
import test_in_force_shown_20261225 as IFS  # noqa: E402
import test_law_not_stated_20261224 as NS  # noqa: E402
import test_review_loop_20261214 as RL  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import review_call  # noqa: E402

LEASE_F, AMEND_F = "lease.docx", "amend.docx"
LEASE = ["OFFICE LEASE", "Dated 12 March 2021",
         "1. Definitions",
         '1.8 "Base Year" means calendar year 2022.',
         "3. Term",
         "3.3 Renewal option. Landlord must receive that notice not earlier than twelve (12) months and not later than nine (9) months before the Expiration Date.",
         "3.5 Early termination by Tenant. At any time after the end of the third (3rd) Lease Year, Tenant may end this Lease by giving Landlord "
         "not less than twelve (12) months' written notice and paying a fee equal to four (4) months of the Base Rent.",
         "5. Operating Expenses",
         "7.1 Tenant will pay the Operating Expenses statement not later than twelve (12) months before the Expiration Date.",
         "6.1 Tenant has paid Landlord a Security Deposit of seventy-six thousand five hundred dollars.",
         "5.4 For the purpose of Section 5.1, Controllable Operating Expenses for a calendar year will not be treated as exceeding Controllable Operating "
         "Expenses for the preceding calendar year by more than four percent (4%).",
         "22. Notices",
         "22.1 A notice under this Lease must be in writing and delivered by hand or by courier with proof of delivery. A notice sent only by email is not "
         "effective. Notices to Landlord go to Saltmarsh Lantern Properties LP, Management Office, Suite 100, 200 Pelican Causeway."]
AMEND = ["FIRST AMENDMENT TO OFFICE LEASE", "Dated 9 September 2024",
         'A. Landlord and Tenant are the parties to an Office Lease dated 12 March 2021 (the "Lease").',
         "5. Renewal option. Section 3.3 of the Lease is deleted and replaced with the following: \"3.3 Renewal option. Landlord must receive that notice "
         "not earlier than eighteen (18) months and not later than twelve (12) months before the Expiration Date.\"",
         "6. Early termination. Section 3.5 of the Lease (Early termination by Tenant) is deleted.",
         "7. Operating Expenses. For periods on and after 1 August 2026, \"Base Year\" means calendar year 2026. Section 5.4 of the Lease "
         "(the limit on Controllable Operating Expenses) continues to apply.",
         "10. Landlord's address for notices. The address for notices to Landlord in Section 22.1 of the Lease is replaced with: "
         "Saltmarsh Lantern Properties LP, Asset Management, 9th Floor."]
# the words as the stored lists carry them
Q_PLAIN = 'Section 6.1 states "Tenant has paid Landlord a Security Deposit of seventy-six thousand five hundred dollars". This meets the standard.'
Q_EMAIL = 'Section 22.1 states "A notice sent only by email is not effective". The standard asks for email; this does not meet it.'
Q_54 = ('Section 5.4 states "Controllable Operating Expenses for a calendar year will not be treated as exceeding Controllable Operating Expenses for the '
        'preceding calendar year by more than four percent (4%)". This meets the standard.')
Q_18 = "Section 1.8 states \"'Base Year' means calendar year 2022.\" The First Amendment resets it. This meets the standard."
Q_33 = ('Section 3.3 states "Landlord must receive that notice not earlier than twelve (12) months and not later than nine (9) months before the '
        'Expiration Date". This meets the standard.')
Q_35 = ('Section 3.5 states "Tenant may end this Lease by giving Landlord not less than twelve (12) months\' written notice and paying a fee equal to four '
        '(4) months of the Base Rent". This meets the standard.')
Q_33_AND_EMAIL = Q_33 + ' Section 22.1 also states "A notice sent only by email is not effective".'
Q_33_NEW = ('Clause 5 of the First Amendment states "Landlord must receive that notice not earlier than eighteen (18) months and not later than twelve (12) '
            'months before the Expiration Date". This meets the standard.')
ROWS = [(2, "Renewal option", "Renewal notice up to 9 months before the term ends"), (4, "Early termination", "Tenant may end the lease on 12 months notice"),
        (7, "Base year", "The base year is the year the term starts"), (11, "Operating expenses", "Increases of at most 4 percent a year"),
        (14, "Notices", "Email is an accepted way to give notice")]


def _j(later, lc, names, effect="sets"):
    return {"earlier": LEASE_F, "names": list(names), "later": later, "later_clause": lc, "effect": effect, "words": "x y", "found": True, "asked_at": 1.0}


JUDGED = [_j(AMEND_F, "5", ["3.3"]), _j(AMEND_F, "6", ["3.5"]), _j(AMEND_F, "7", ["5.4"]), _j(AMEND_F, "10", ["22.1"])]


def _rec(h, findings: dict, judged=JUDGED):
    """A list of the five rows above; findings = {row number: (clause cell, finding)}; the rows not given quote a clause no later clause names."""
    d = h / "documents"
    d.mkdir(exist_ok=True)
    RL._docx(d / LEASE_F, "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln.replace("&", "&amp;") for ln in LEASE))
    RL._docx(d / AMEND_F, "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln.replace("&", "&amp;") for ln in AMEND))
    RL._xlsx(d / "checklist.xlsx", {"Checklist": [["#", "Checklist item", "Firm's standard position", "Where to look"]] + [[n, t, s, "Clause"] for n, t, s in ROWS]})
    RL._xlsx(d / "issues.xlsx", {"Issue list": [NS.HEAD] + [[n, t, s, "{{clause_%d}}" % n, "{{finding_%d}}" % n, "{{note_%d}}" % n] for n, t, s in ROWS]})
    out = h / "outputs"
    out.mkdir(exist_ok=True)
    fields, vals = [], {}
    for n, _t, _s in ROWS:
        cl, fd = findings.get(n, ("Section 6.1", Q_PLAIN))
        vals.update({"clause_%d" % n: cl, "finding_%d" % n: fd, "note_%d" % n: ""})
        fields += [{"name": "clause_%d" % n, "value": cl}, {"name": "finding_%d" % n, "value": fd}, {"name": "note_%d" % n, **NS.BLANK, "value": ""}]
    draft = out / "issue-list-DRAFT.xlsx"
    RL._xlsx(draft, {"Issue list": [NS.HEAD] + [[n, t, s, vals["clause_%d" % n], vals["finding_%d" % n], vals["note_%d" % n]] for n, t, s in ROWS]})
    reads = [{"kind": "read", "path": str(d / n)} for n in (LEASE_F, AMEND_F, "checklist.xlsx")]
    rec = {"template": "issues.xlsx", "template_path": str(d / "issues.xlsx"), "output": draft.name, "status": "DRAFT", "reviews": 0,
           "fields": fields, "reads": reads, "calcs": [], "marks": {"on": True, "notes": []}}
    if judged is not None:
        rec["later_effect"] = judged
    return rec, draft


def _prep(monkeypatch, mode="report"):
    FS._clean(monkeypatch)
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_IN_FORCE", mode)
    monkeypatch.setenv("CRISSA_FILL_IN_FORCE_SHOWN", "1")
    monkeypatch.setenv("CRISSA_FILL_LATER_EFFECT", "1")


def _check(home, monkeypatch, findings, mode="report", judged=JUDGED):
    _prep(monkeypatch, mode)
    rec, draft = _rec(home, findings, judged)
    return review_call.check(rec, draft, roots=[home / "documents", home])


def _named(res):
    return sorted(res["quote_in_force_would"])


# ------------------------------------------------------------------ the false flags: a clause kept, or changed in one part, leaves the rest in force
def test_a_quotation_of_the_part_of_a_clause_that_stays_is_not_named_when_a_later_clause_replaces_its_address(home, monkeypatch):
    res = _check(home, monkeypatch, {14: ("Section 22.1", Q_EMAIL)})
    assert _named(res) == [], res["quote_in_force_reasons"]                       # stored: finding_14 named in 6 of 6 qf first lists, every one fine


def test_a_quotation_of_a_clause_that_a_later_clause_says_continues_to_apply_is_not_named(home, monkeypatch):
    res = _check(home, monkeypatch, {11: ("Section 5.4", Q_54)})
    assert _named(res) == [], res["quote_in_force_reasons"]                       # stored: qf2B1-lease-3 finding_7


def test_a_row_that_quotes_replaced_words_and_a_clause_in_force_is_fine(home, monkeypatch):
    res = _check(home, monkeypatch, {2: ("Section 3.3", Q_33_AND_EMAIL)})
    assert _named(res) == [], res["quote_in_force_reasons"]


# ------------------------------------------------------------------ the rows that ARE named stay named
def test_a_quotation_the_later_clause_restates_with_other_figures_is_named(home, monkeypatch):
    res = _check(home, monkeypatch, {2: ("Section 3.3", Q_33)})
    assert _named(res) == ["finding_2"]
    r = res["quote_in_force_reasons"][0]
    assert (r["clause"], r["file"], r["later"], r["later_clause"]) == ("3.3", LEASE_F, AMEND_F, "5")


def test_a_quotation_of_a_clause_the_later_one_names_by_number_and_heading_is_named(home, monkeypatch):
    res = _check(home, monkeypatch, {4: ("Section 3.5", Q_35)})
    assert _named(res) == ["finding_4"]
    assert res["quote_in_force_reasons"][0]["later_clause"] == "6"


def test_a_row_that_quotes_the_later_clause_itself_is_not_named(home, monkeypatch):
    res = _check(home, monkeypatch, {2: ("Section 3.3", Q_33_NEW)})
    assert _named(res) == []


# ------------------------------------------------------------------ the miss: a definition restated under the later clause's own number
def test_a_definition_the_later_clause_restates_is_named_though_it_names_another_clause(home, monkeypatch):
    res = _check(home, monkeypatch, {7: ("Section 1.8", Q_18)})
    assert _named(res) == ["finding_7"], res["quote_in_force_reasons"]            # stored: qf1B1-lease-2 finding_7 (the only (b) row the hold missed)
    r = res["quote_in_force_reasons"][0]
    assert (r["clause"], r["file"], r["later"], r["later_clause"]) == ("1.8", LEASE_F, AMEND_F, "7")


def test_only_a_later_clause_the_brain_judged_sets_stands(home, monkeypatch):
    judged = [_j(AMEND_F, "7", ["5.4"], effect="reports")]
    res = _check(home, monkeypatch, {7: ("Section 1.8", Q_18)}, judged=judged)
    assert _named(res) == []
    res = _check(home, monkeypatch, {7: ("Section 1.8", Q_18)}, judged=None)
    assert _named(res) == []


# ------------------------------------------------------------------ what the held reason and the fix line say at 1
def test_at_one_the_reason_and_the_fix_line_name_the_clause_in_force_with_its_document(home, monkeypatch):
    res = _check(home, monkeypatch, {7: ("Section 1.8", Q_18)}, mode="1")
    f = next(x for x in res["flags"] if "finding_7" in x)
    assert "clause 7 of amend.docx" in f and "restates" in f and "lease.docx" in f
    fix = next(x for x in res["fixes"] if x.startswith("finding_7:"))
    assert "clause 1.8 of lease.docx" in fix and "clause 7 of amend.docx" in fix and "a later document dated 9 September 2024" in fix
    why = next(w for w in res["why"] if w.get("kind") == review_call.IN_FORCE_KIND)
    assert (why["later"], why["later_clause"]) == (AMEND_F, "7")                 # the fix ask shows that clause's own words first (job_chain reads these two keys)


def test_a_clause_named_by_number_keeps_the_words_of_before(home, monkeypatch):
    res = _check(home, monkeypatch, {2: ("Section 3.3", Q_33)}, mode="1")
    f = next(x for x in res["flags"] if "finding_2" in x)
    assert f == ("QUOTE NOT IN FORCE: finding_2 quotes only lease.docx for clause 3.3, and clause 5 of amend.docx, a later document, names that clause")


# ------------------------------------------------------------------ the shipped value: nothing held, nothing else moves
def test_at_report_the_check_differs_from_off_in_the_would_record_alone(home, monkeypatch):
    fs = {2: ("Section 3.3", Q_33), 7: ("Section 1.8", Q_18), 11: ("Section 5.4", Q_54), 14: ("Section 22.1", Q_EMAIL)}
    rep = _check(home, monkeypatch, fs, mode="report")
    off = _check(home, monkeypatch, fs, mode="0")
    keep = lambda r: json.dumps({k: v for k, v in r.items() if k not in ("quote_in_force_would", "quote_in_force_reasons", "notes")}, sort_keys=True, default=str)  # noqa: E731
    assert keep(rep) == keep(off)
    assert rep["flags"] == [] and _named(rep) == ["finding_2", "finding_7"]


# ------------------------------------------------------------------ the function, without the checker
def test_in_force_hit_without_the_quoted_words_is_the_one_of_before():
    units = IFS._doc(LEASE_F, LEASE) + IFS._doc(AMEND_F, AMEND)
    spans = review_call.clause_spans(units)
    dates = review_call.doc_dates(units)
    old = review_call.in_force_hit([(LEASE_F, "22.1")], dates, spans)
    assert old is not None and old["later"] == AMEND_F                             # no words given: a clause that is named is named, as before


# ------------------------------------------------------------------ guards added with the mend
Q_NS = 'Not stated. The Lease does not give the audit right: clause 1.8 reads "\'Base Year\' means calendar year 2022", which is a definition and no audit right.'
Q_71 = 'Section 7.1 states "Tenant will pay the Operating Expenses statement not later than twelve (12) months before the Expiration Date". Meets.'


def test_a_row_that_says_not_stated_claims_nothing_from_the_clause_it_quotes_as_searched(home, monkeypatch):
    res = _check(home, monkeypatch, {7: ("Not stated", Q_NS)})
    assert _named(res) == []                                                       # stored: qf1B1-lease-2 finding_8, the audit row that quotes 1.8 as the clause it searched


def test_a_run_of_words_that_stands_in_a_later_clause_about_another_clause_proves_nothing(home, monkeypatch):
    res = _check(home, monkeypatch, {7: ("Section 7.1", Q_71)})                    # 'not later than twelve (12) months before the Expiration Date' is in clause 5 too: about 3.3
    assert _named(res) == []


def test_in_force_hit_with_the_quoted_words_names_the_replaced_words_and_not_the_clause_that_stays():
    units = IFS._doc(LEASE_F, LEASE) + IFS._doc(AMEND_F, AMEND)
    spans, dates, heads = review_call._ifs().context(units)
    from crissa_bridge import later_effect
    parts = lambda s: [review_call.quote_toks(s)]                                   # noqa: E731
    with later_effect.scope(later_effect.judged_map(JUDGED)):
        old = review_call.in_force_hit([(LEASE_F, "22.1")], dates, spans, heads, [parts("A notice sent only by email is not effective")])
        assert old is None
        hit = review_call.in_force_hit([(LEASE_F, "3.3")], dates, spans, heads, [parts("not earlier than twelve (12) months and not later than nine (9) months")])
        assert (hit["later"], hit["later_clause"]) == (AMEND_F, "5") and "how" not in hit
        hit = review_call.in_force_hit([(LEASE_F, "1.8")], dates, spans, heads, [parts("Base Year means calendar year 2022")])
        assert (hit["later"], hit["later_clause"], hit["how"]) == (AMEND_F, "7", "restates")
        mixed = review_call.in_force_hit([(LEASE_F, "3.3"), (LEASE_F, "22.1")], dates, spans, heads,
                                         [parts("not earlier than twelve (12) months and not later than nine (9) months"), parts("A notice sent only by email is not effective")])
        assert mixed is None                                                        # one proof stands in force: the row quotes the text in force too
