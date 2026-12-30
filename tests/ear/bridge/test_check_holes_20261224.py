"""12-24 (build 31, check-holes: four small faults of the law check and the row-fix road, found in the foreman's fenced rounds
r31j / r31k / r31l / r31m2). Invented text only; a stand-in brain, no port. The values below are COPIED from the stored records
(a test never reads the rehearsal folders).

(a) A list stamped CHECKED with no quotation proved: the brain wrote the clause number AND words into the clause column
    ('1.2 "Discloser" means ...'); the cell is longer than a bare reference, so the proof saw 0 rows. A clause cell that BEGINS with a
    clause label is read as that reference, its quotation marks are the row's quotations, and a clause cell that is no reference is named.
(b) The memo is held for naming a clause with no quotation: CRISSA_REVIEW_LONE_QUOTE (0 | report | 1; code default report) governs ONLY the
    NO QUOTE of a lone field; a misquote in a lone field stays a hold under CRISSA_REVIEW_QUOTE_PROOF.
(c) A row-fixed file lost the kept rows' calculations: the new record carries the held record's calcs and reads.
(d) A named clause that is only a heading: the row-fix ask shows its sub-clauses; words of 11.2 under a row citing 11 are proved."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_review_loop_20261214 as RL  # noqa: E402
import test_law_not_stated_20261224 as NS  # noqa: E402
import test_law_quote_20261224 as LQ  # noqa: E402
import test_memo_rows_20261224 as MR  # noqa: E402
import test_fill_fix_rows_20261224 as FX  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from test_job_chain_20261216 import jc, _run  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain, review_call  # noqa: E402

# ---- (a) the shape of r31m2-nda-1 issue-list-filled-CHECKED: clause cells that carry words after the number
LONG = {
    "clause_3": 'Clause 12.1 "will not exceed the Fees paid by the Client in the three (3) months" caps the liability of the Vendor',
    "clause_4": "11.1 The Client will defend, indemnify and hold harmless the Vendor from and against any and all claims",
    "clause_6": '6.2 Each invoice is payable within thirty (30) days of the invoice date, "Schedule B" says otherwise at B.2',
    "clause_7": "9.1 The Vendor will maintain administrative, technical and physical safeguards for Client Data",
    "clause_8": "7.3 Clause 7.1 does not apply to information that is or becomes public",
}
NO_WORDS = {"finding_3": "Does not meet. The cap is three months of fees, which is less than the firm's twelve.",
            "finding_4": "Does not meet. The Client indemnifies the Vendor even for the Client's own fault.",
            "finding_6": "Does not meet. The two payment terms conflict.",
            "finding_7": "Does not meet. No breach notice is required.",
            "finding_8": "Meets. Confidentiality survives five years."}


def _long(**over) -> list:
    f = {k: {"value": v} for k, v in dict(LONG, **NO_WORDS).items()}
    for n in (3, 4, 6, 7, 8):
        f["note_%d" % n] = dict(NS.BLANK, value="")
    for k, v in over.items():
        f[k] = v if isinstance(v, dict) else {"value": v}
    return [dict({"name": k}, **v) for k, v in sorted(f.items())]


def _why(res) -> list:
    return sorted((w["kind"], w["field"]) for w in res.get("why") or [] if w.get("kind") in review_call.QUOTE_KINDS)


def test_a_clause_cell_that_begins_with_a_label_is_read_as_that_reference():
    f = review_call.cell_refs
    assert f("Clause 6.2; Schedule B, B.2") == ["6.2", "b.2"]                       # a short reference cell: as before
    assert f("Not stated") == [] and f("") == []
    assert f('1.2 "Discloser" means Brassfathom when it makes Confidential Information available') == ["1.2"]
    assert f("3.1 Clause 2 does not apply to information that is or becomes public through no fault of the Recipient") == ["3.1"]
    assert f("Effective Date: 14 December 2026, the parties are named in the opening paragraph of the draft") == []
    assert f("6.2, 6.3 and 7.1 Each invoice is payable within thirty (30) days of the invoice date, so says the clause") == ["6.2", "6.3", "7.1"]


def test_the_stored_shape_the_proof_sees_every_row_of_the_table(home, monkeypatch):
    """r31m2-nda-1: quote_seen was absent (0 rows) because the clause cells were longer than a bare reference."""
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "0")
    res = NS._check(home, *NS._record(home, _long()))
    assert res["quote_seen"].get("rows") == 5, res["quote_seen"]
    assert ("NO QUOTE", "finding_4") in _why(res) and ("NO QUOTE", "finding_7") in _why(res)      # the findings with no quotation are named


def test_the_words_between_quotation_marks_in_the_clause_cell_are_the_rows_quotations_and_are_proved(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "0")
    res = NS._check(home, *NS._record(home, _long()))
    assert ("NO QUOTE", "finding_3") not in _why(res)                             # row 3's clause cell quotes its clause (proved at 12.1)
    bad = LONG["clause_3"].replace("three (3) months", "six (6) months")
    res = NS._check(home, *NS._record(home, _long(clause_3=bad)))
    assert ("MISQUOTE", "clause_3") in _why(res)


def test_a_clause_cell_that_is_no_reference_is_seen_and_held_with_a_plain_reason(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "0")
    cell = "Effective Date: 14 December 2026"                                      # r31m2-nda-1 clause_1
    res = NS._check(home, *NS._record(home, _long(clause_7=cell)))
    assert res["quote_seen"].get("rows") == 5
    hit = [f for f in res["flags"] if f.startswith("NO QUOTE: finding_7")]
    assert hit and "its clause cell reads \"Effective Date: 14 December 2026\"" in hit[0] and "names no clause" in hit[0], res["flags"]


def test_a_table_of_bare_references_is_judged_as_before(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    res = NS._check(home, *NS._record(home, LQ._bar()))
    assert res["flags"] == [] and res["quote_seen"]["rows"] == 5 and res["quote_seen"]["proved"] == 6


# ---- (b) the memo's lone fields
def _memo(home, **f):
    return MR._memo_record(home, **f)


MEMO = {"a_misquote": 'Clause 12.1: "will not exceed the Fees paid in the three months before the claim"',
        "b_elsewhere": 'Clause 12.1: "payable within thirty (30) days of the invoice date"',
        "c_none": "Clause 12.1 caps the cap at three months of Fees; see clause 11.1.",
        "d_no_clause": "The cap is low.",
        "e_term": 'Clause 12.1: "cap"'}


def test_the_lone_quote_switch_reader():
    assert review_call.lone_quote_mode({}) == "report"
    assert review_call.lone_quote_mode({"CRISSA_REVIEW_LONE_QUOTE": "1"}) == "1"
    assert review_call.lone_quote_mode({"CRISSA_REVIEW_LONE_QUOTE": "0"}) == "0"
    assert review_call.lone_quote_mode({"CRISSA_REVIEW_LONE_QUOTE": "on"}) == "1"


def test_report_a_memo_field_that_names_a_clause_with_no_quotation_is_noted_not_held(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    monkeypatch.delenv("CRISSA_REVIEW_LONE_QUOTE", raising=False)
    res = NS._check(home, *_memo(home, **MEMO))
    held = sorted(f.split(":")[0] + ":" + f.split(":")[1].split()[0] for f in res["flags"])
    assert held == ["MISQUOTE:a_misquote", "QUOTE NOT AT THE CITED CLAUSE:b_elsewhere"], res["flags"]     # a misquote stays a hold
    assert res["lone_quote_would"] == ["c_none", "e_term"]
    assert [r["field"] for r in res["lone_quote_reasons"]] == ["c_none", "e_term"]
    assert any("not held" in n and "c_none" in n for n in res["notes"]), res["notes"]
    assert not any(r["kind"] == "NO QUOTE" for r in res["quote_reasons"])


def test_one_is_todays_hold_and_zero_looks_for_no_quote_no_more(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    monkeypatch.setenv("CRISSA_REVIEW_LONE_QUOTE", "1")
    res = NS._check(home, *_memo(home, **MEMO))
    assert sorted(f.split(":")[1].split()[0] for f in res["flags"]) == ["a_misquote", "b_elsewhere", "c_none", "e_term"]
    assert res.get("lone_quote_would") == []
    monkeypatch.setenv("CRISSA_REVIEW_LONE_QUOTE", "0")
    res = NS._check(home, *_memo(home, **MEMO))
    assert sorted(f.split(":")[1].split()[0] for f in res["flags"]) == ["a_misquote", "b_elsewhere"]
    assert res.get("lone_quote_would") == [] and not any("not held" in n for n in res["notes"])


def test_the_record_keeps_the_noted_fields_when_the_file_is_checked(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    monkeypatch.delenv("CRISSA_REVIEW_LONE_QUOTE", raising=False)
    rec, draft = _memo(home, liability_cap="Clause 12.1 caps it at three months of Fees.")
    review_call.record_path(draft).write_text(json.dumps(rec), encoding="utf-8")
    out = review_call.run("review_deliverable", {"deliverable": draft.name}, roots=[home / "documents", home])
    assert out.startswith("REVIEW PASSED"), out
    saved = json.loads(review_call.record_path(draft).read_text())
    assert saved["lone_quote_would"] == ["liability_cap"] and saved["last_flags"] == []


# ---- (c) a row-fixed file keeps the kept rows' calculations
CALC = {"kind": "calc", "ts": 1.0, "args": {"expression": "45 * 30", "action": "expr"}, "result": "Result: 1,350 (exact: 1350)",
        "label": "Payment terms weighting"}                 # (the stored one was 229154.4 - 57288.6 = 171,865.8; here the inputs are lines of the invented MSA)
CALC_OTHER = {"kind": "calc", "ts": 2.0, "args": {"expression": "5 - 3", "action": "expr"}, "result": "Result: 2 (exact: 2)", "label": "gap"}
FIGURE_ROW = ("Clause 6.2 and Schedule B, B.2 give two payment terms. The firm's weighting of the two terms comes to $1,350, which does not meet the standard.")


def _fig_record(h, calcs):
    fields = NS._fields(finding_3={"value": FIGURE_ROW, "origin": "calculation", "starred": True, "mark": "worked"})
    rec, draft = NS._record(h, fields)
    rec["calcs"] = list(calcs)
    return rec, draft


def test_a_kept_row_whose_figure_is_a_calculation_traces_only_when_the_record_carries_the_calculation(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "0")
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "0")
    first = NS._check(home, *_fig_record(home, [CALC, CALC_OTHER]))
    assert not any("1,350" in f for f in first["flags"]), first["flags"]       # the first file: traced as a calculation
    lost = NS._check(home, *_fig_record(home, [CALC_OTHER]))
    assert any("1,350" in f for f in lost["flags"]), lost["flags"]             # the row-fixed file as it was: the figure is no one's


def test_the_row_fixed_files_record_carries_the_held_records_calcs_and_reads(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")
    monkeypatch.setenv("CRISSA_FILL_REPAIR_SEES", "1")
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    monkeypatch.setenv("CRISSA_REVIEW_CLAUSE_CELL", "1")
    LQ._issues(jc)
    RL._docx(jc / "documents" / "msa.docx", "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln for ln in NS.MSA))
    held, _side = FX._first(jc, monkeypatch)
    hp = jc / "outputs" / (held["output"].rsplit(".", 1)[0] + ".review.json")
    extra_read = {"kind": "read", "path": str(jc / "documents" / "extra-held-only.docx"), "sheet": None, "page_start": None, "page_end": None}
    held["calcs"] = list(held.get("calcs") or []) + [CALC]
    held["reads"] = list(held.get("reads") or []) + [extra_read]
    hp.write_text(json.dumps(held), encoding="utf-8")
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    answers = [{"finding_4": LQ.BAR["finding_4"], "finding_6": LQ.BAR["finding_6"], "finding_8": LQ.BAR["finding_8"]}]
    _f, _x, side, _st = FX._go(jc, monkeypatch, answers=answers)
    new = FX._rec(jc, side["written"]["name"].rsplit(".", 1)[0] + ".review.json")
    assert new["fix_rows"]["round"] == 1
    keys = [json.dumps(c.get("args"), sort_keys=True) + str(c.get("result")) for c in new["calcs"]]
    assert json.dumps(CALC["args"], sort_keys=True) + CALC["result"] in keys and len(keys) == len(set(keys))      # carried, no twin
    paths = [str(r.get("path")) for r in new["reads"]]
    assert str(jc / "documents" / "extra-held-only.docx") in paths
    assert paths.count(str(jc / "documents" / "extra-held-only.docx")) == 1, new["reads"]
    assert len(paths) == 3          # the fill's own two reads of msa.docx (as before this change) + the held record's read that the new one lacked; none twice


# ---- (d) a named clause that is only a heading
NDA = [("10", "10. Governing Law and Courts"),
       ("10.1", "10.1 This Agreement is governed by the laws of the State of Easton. The parties submit to the exclusive jurisdiction of the courts of the State of Easton."),
       ("11", "11. General"),
       ("11.1", "11.1 This Agreement is the entire agreement between the parties on its subject and replaces all earlier discussions about it."),
       ("11.2", "11.2 A change to this Agreement is effective only if it is in writing and signed by both parties."),
       ("11.3", "11.3 Neither party may assign this Agreement without the other party's prior written consent."),
       ("11.4", "11.4 Clauses 2, 3, 4, 5, 6.2, 7, 8 and 10 continue after this Agreement ends."),
       ("12", "12. Long Heading With Words Enough To Pass The Floor Of Forty Characters Alone")]


def _nda_docs():
    return {"docs": [{"file": "02_mutual_nda.docx", "clauses": [{"label": a, "text": b} for a, b in NDA]}]}


def test_a_heading_clause_in_the_row_fix_ask_shows_its_sub_clauses():
    held = {"clause_14": "Clause 11", "finding_14": 'Clause 11, "General" was searched.'}
    reason = {"kind": "NO QUOTE", "field": "finding_14", "says": "the row carries no exact words of clause 11", "where": "02_mutual_nda.docx, line 69"}
    out = job_chain._row_clause_lines(_nda_docs(), held, "finding_14", reason)
    assert "Clause 11 reads (02_mutual_nda.docx): 11. General" in out
    for lab in ("11.1", "11.2", "11.3", "11.4"):
        assert "Clause %s reads (02_mutual_nda.docx): 11" % lab in out, out
    assert "10.1" not in out and "Clause 12 " not in out


def test_a_clause_with_its_own_sentence_does_not_pull_in_its_sub_clauses():
    held = {"finding_2": "Clause 10.1 provides it."}
    out = job_chain._row_clause_lines(_nda_docs(), held, "finding_2", {"says": "no words of clause 10.1"})
    assert out.count("\n") == 0 and "Clause 10.1 reads" in out


def test_the_expansion_is_bounded():
    many = [("5", "5. Misc")] + [("5.%d" % i, "5.%d Sub clause number %d of the heading, with words." % (i, i)) for i in range(1, 15)]
    d = {"docs": [{"file": "x.docx", "clauses": [{"label": a, "text": b} for a, b in many]}]}
    out = job_chain._row_clause_lines(d, {"finding_1": "Clause 5."}, "finding_1", {"says": "no words of clause 5"})
    assert out.count("\n") + 1 <= 1 + job_chain.HEADING_SUBS_MAX


def test_words_of_a_sub_clause_under_a_row_citing_its_clause_are_proved_and_under_another_clause_are_not(home, monkeypatch):
    """7.3 is a sub-clause of 7: its words are words of clause 7 (proved); the same words under a row citing 9 are at another clause."""
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "0")
    words = "does not apply to information that is or becomes public through no fault of the Recipient"
    f8 = "Meets. Clause 7: \"%s\"." % words
    res = NS._check(home, *NS._record(home, LQ._bar(clause_8="Clause 7", finding_8=f8)))
    assert res["flags"] == [], res["flags"]
    res = NS._check(home, *NS._record(home, LQ._bar(clause_8="Clause 9", finding_8=f8.replace("Clause 7", "Clause 9"))))
    assert _why(res) == [("QUOTE NOT AT THE CITED CLAUSE", "finding_8")], res["flags"]
