"""12-25 (build 31 wave 11, S9 nda-holds). Invented text only; no brain, no outside call, no rehearsal folder read (every value below is
COPIED from the stored r35 / r38 NDA records).

The fault, counted on the stored records: the invented NDA reaches CHECKED in 15 of 36 runs of the two back-to-back rounds; the rows that
hold the rest are NO QUOTE rows that DO carry words of the clause.
(a) A finding that opens with the clause's own quoted term ('1.2 "Discloser" means Brassfathom ... receives it."') is read by
    quoted_runs as the one word 'Discloser' (its marks pair in order) and the long exact run is never looked up.
    CRISSA_REVIEW_QUOTE_RUN (code default 0): the stretch between ANY two marks of a line is looked up too, at the cited clause.
(b) The opening lines of a document (above its first numbered clause) hold the parties and the date: an exact run from them proves a row
    that cites the document's first clause (its lead-in) or none; and the reason of a row whose clause cell names no clause says where the
    words of the opening lines are.
(c) A 'Not stated' row: the reason stated nothing the model could act on (CRISSA_REVIEW_NOT_STATED_SAYS, code default 0).
(d) Row 11 (a clause the other side struck in full): CRISSA_FILL_STRUCK_SHOWN (code default 0) puts the fact where the clause is shown.
Switches off: not one character of a reason, a fix line or an ask moves."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_review_loop_20261214 as RL  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import job_chain, review_call  # noqa: E402

RUN = "CRISSA_REVIEW_QUOTE_RUN"
SAYS = "CRISSA_REVIEW_NOT_STATED_SAYS"
STRUCK = "CRISSA_FILL_STRUCK_SHOWN"

NDA = [
    "MUTUAL NON-DISCLOSURE AGREEMENT",
    'Between Thistlewick Tidal Instruments LLC, a State of Westmark limited liability company ("Thistlewick"), and Brassfathom Maritime '
    'Systems Inc., a State of Easton corporation ("Brassfathom").',
    "Effective Date: 14 December 2026.",
    "The parties wish to exchange information for the Purpose, and agree as follows.",
    "1. Definitions",
    '1.2 "Discloser" means Brassfathom when it makes Confidential Information available, and "Recipient" means Thistlewick when it receives it.',
    '1.3 "Representatives" means a party\'s directors, officers, employees and professional advisers and, in the case of Brassfathom, its '
    "affiliate Brassfathom Dredging Ltd, who need to know the Confidential Information for the Purpose and who are bound by duties of "
    "confidentiality at least as protective as this Agreement.",
    "2. Obligations of the Recipient",
    "2.1 The Recipient will keep the Discloser's Confidential Information confidential, will use it only for the Purpose, and will not "
    "disclose it to anyone other than its Representatives.",
    "6. Term",
    "6.2 The Recipient's obligations for each item of Confidential Information continue for two (2) years after the date on which that item "
    "was made available.",
    "11. General",
    "11.1 This Agreement is the entire agreement between the parties on its subject and replaces all earlier discussions about it.",
    "11.2 A change to this Agreement is effective only if it is in writing and signed by both parties.",
]
HEAD = ["#", "Checklist item", "Firm's standard position", "Clause reference", "Finding", "Note"]
ROWS = [(1, "Parties and effective date", "Each party is named in full; the effective date is the date the parties agreed"),
        (2, "Mutuality", "Each party is bound as the recipient of the other party's information"),
        (4, "Who may receive the information", "Representatives only, each bound by duties at least as protective"),
        (6, "How long the duty lasts", "At least 3 years"),
        (14, "Addresses for notices", "The agreement states an address for notices for each party")]
BLANK = {"source": "left blank: room for a remark, nothing to add"}

F1_MARKED = ('Clause 1 (preamble and Effective Date): "Effective Date: 14 December 2026." The parties are named in full and the effective '
             "date is stated as 14 December 2026, which meets the firm's standard position.")                       # r35A2-nda-1
F1_NAMES = ("Clause 1 names Thistlewick Tidal Instruments LLC and Brassfathom Maritime Systems Inc. in full. The Effective Date is 14 "
            "December 2026, changed from 7 December 2026. This meets the standard.")                               # r38B2-nda-1
F2_LONG = ('Clause 1.2 states: "Discloser" means Brassfathom when it makes Confidential Information available, and "Recipient" means '
           'Thistlewick when it receives it." The original mutual definition has been changed to a one-way definition. This does not meet '
           "the firm's standard that each party is bound as the recipient of the other party's information.")        # r38B2-nda-1, 2nd record
F2_DOUBLED = ('1.2 ""Discloser" means Brassfathom when it makes Confidential Information available, and "Recipient" means Thistlewick '
              'when it receives it." One-way. This does not meet the standard.')                                    # r38A1-nda-1 (passed)
F2_PARAPHRASE = ('Clause 1.2 states: "Discloser" means Brassfathom and "Recipient" means Thistlewick, so the definitions are one-way. '
                 "This does not meet the standard.")                                                               # 2 words a run, no run of the clause's
F2_OTHER_CLAUSE = ('Clause 1.2 states: "Representatives" means a party\'s directors, officers, employees and professional advisers." '
                   "This does not meet the standard.")                                                           # words of 1.3 at 1.2
F4_LONG = ('Clause 1.3 states: "Representatives" means a party\'s directors, officers, employees and professional advisers and, in the '
           "case of Brassfathom, its affiliate Brassfathom Dredging Ltd, who need to know the Confidential Information for the Purpose and "
           'who are bound by duties of confidentiality at least as protective as this Agreement." The affiliate is named, which meets '
           "the standard.")                                                                                      # r38B2-nda-1, 2nd record
F6_PARA = "Clause 6.2 sets the duty at two (2) years; the trade-secret carve-out was deleted. This does not meet the standard."
F14 = ("Not stated. Clause 11 (General) was searched; it covers entire agreement, amendments, assignment, survival and counterparts "
       "but does not state an address for notices for each party.")                                                # r38A2-nda-1
F14_QUOTED = ('Not stated. Clause 11 (General) was searched; it covers "This Agreement is the entire agreement between the parties" and '
              "does not state an address for notices for each party.")


def _record(h: Path, f1="", f2="", f4="", f6="", f14="", cells=None) -> tuple[dict, Path]:
    d = h / "documents"
    RL._docx(d / "nda.docx", "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln.replace("&", "&amp;") for ln in NDA))
    RL._xlsx(d / "issues.xlsx", {"Issue list": [HEAD] + [
        [n, t, s, "{{clause_%d}}" % n, "{{finding_%d}}" % n, "{{note_%d}}" % n] for n, t, s in ROWS]})
    cl = {1: "Clause 1 (preamble and Effective Date)", 2: "1.2", 4: "1.3", 6: "6.2", 14: "Not stated"}
    cl.update(cells or {})
    fd = {1: f1 or F1_MARKED, 2: f2 or F2_LONG, 4: f4 or F4_LONG, 6: f6 or F6_PARA, 14: f14 or F14}
    fields = []
    for n, _t, _s in ROWS:
        fields += [{"name": "clause_%d" % n, "value": cl[n]}, {"name": "finding_%d" % n, "value": fd[n]},
                   dict({"name": "note_%d" % n}, value="", **BLANK)]
    out = h / "outputs"
    out.mkdir(exist_ok=True)
    draft = out / "issue-list-DRAFT.xlsx"
    vals = {x["name"]: x["value"] for x in fields}
    RL._xlsx(draft, {"Issue list": [HEAD] + [[n, t, s, vals["clause_%d" % n], vals["finding_%d" % n], vals["note_%d" % n]]
                                             for n, t, s in ROWS]})
    rec = {"template": "issues.xlsx", "template_path": str(d / "issues.xlsx"), "output": draft.name, "status": "DRAFT", "reviews": 0,
           "fields": fields, "reads": [{"kind": "read", "path": str(d / "nda.docx")}], "calcs": [], "marks": {"on": True, "notes": []}}
    return rec, draft


def _quote_hits(h: Path, rec: dict) -> list:
    d = h / "documents"
    units, _n = review_call.source_units(rec["reads"], [d, h], template_path=rec["template_path"])
    return review_call.quote_proof(rec, units, [d, h], seen={})


def _kinds(hits: list) -> list:
    return sorted((x["kind"], x["field"]) for x in hits)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in (RUN, SAYS, STRUCK, "CRISSA_REVIEW_QUOTE_PROOF", "CRISSA_REVIEW_SILENT_PROOF"):
        monkeypatch.delenv(k, raising=False)


# ------------------------------------------------------------------ the stretches
def test_stretches_are_every_pair_of_marks_of_a_line_longest_first():
    v = 'Clause 1.2 states: "Discloser" means Brassfathom when it makes it available, and "Recipient" means Thistlewick."'
    got = review_call.quote_stretches(v)
    assert got[0].startswith("Discloser\" means Brassfathom") and got[0].endswith("means Thistlewick.")
    assert "means Brassfathom when it makes it available, and" in got           # the pair that skips the first term's marks
    assert review_call.quoted_runs(v) == ["Discloser", "Recipient"]                 # the pairing of before: two single words
    assert review_call.quote_stretches("no marks at all") == [] and review_call.quote_stretches('one " mark') == []
    assert review_call.quote_stretches('curly \u201cone two three\u201d here') == ["one two three"]


# ------------------------------------------------------------------ (a) a quotation that opens with the clause's own quoted term
def test_a_the_stored_finding_is_held_off_and_proved_on(home, monkeypatch):
    rec, _d = _record(home)
    assert ("NO QUOTE", "finding_2") in _kinds(_quote_hits(home, rec))                 # r38B2-nda-1: held 'no exact words of clause 1.2'
    assert ("NO QUOTE", "finding_4") in _kinds(_quote_hits(home, rec))                  # r38B2-nda-1: the same for clause 1.3 ('"Representatives" means ...')
    monkeypatch.setenv(RUN, "1")
    assert ("NO QUOTE", "finding_2") not in _kinds(_quote_hits(home, rec))
    assert ("NO QUOTE", "finding_4") not in _kinds(_quote_hits(home, rec))
    seen: dict = {}
    d = home / "documents"
    units, _n = review_call.source_units(rec["reads"], [d, home], template_path=rec["template_path"])
    review_call.quote_proof(rec, units, [d, home], seen=seen)
    assert any(x["field"] == "finding_2" and "clause 1.2" in x["how"] for x in seen["by_run"]), seen


def test_a_the_row_that_was_proved_before_is_proved_the_same_way(home, monkeypatch):
    rec, _d = _record(home, f2=F2_DOUBLED)                                               # r38A1-nda-1 passed
    assert ("NO QUOTE", "finding_2") not in _kinds(_quote_hits(home, rec))
    monkeypatch.setenv(RUN, "1")
    seen: dict = {}
    d = home / "documents"
    units, _n = review_call.source_units(rec["reads"], [d, home], template_path=rec["template_path"])
    review_call.quote_proof(rec, units, [d, home], seen=seen)
    assert not [x for x in seen.get("by_run") or [] if x["field"] == "finding_2"]       # not credited to the new rule


def test_a_a_paraphrase_and_a_wrong_clause_stay_held_with_the_switch_on(home, monkeypatch):
    monkeypatch.setenv(RUN, "1")
    for f2 in (F2_PARAPHRASE, F2_OTHER_CLAUSE):
        rec, _d = _record(home, f2=f2)
        k = _kinds(_quote_hits(home, rec))
        assert ("NO QUOTE", "finding_2") in k or ("QUOTE NOT AT THE CITED CLAUSE", "finding_2") in k, (f2, k)
    rec, _d = _record(home, f6=F6_PARA)
    assert ("NO QUOTE", "finding_6") in _kinds(_quote_hits(home, rec))                  # no mark in the row: nothing to look up


def test_a_words_of_another_clause_inside_a_stretch_are_not_proved_at_the_cited_one(home, monkeypatch):
    """The stretch between two marks is exact words of clause 1.3, the row cites 1.2: held, as the paired reading holds it."""
    monkeypatch.setenv(RUN, "1")
    rec, _d = _record(home, f2=F2_OTHER_CLAUSE)
    assert ("NO QUOTE", "finding_2") in _kinds(_quote_hits(home, rec))
    d = home / "documents"
    seen: dict = {}
    units, _n = review_call.source_units(rec["reads"], [d, home], template_path=rec["template_path"])
    review_call.quote_proof(rec, units, [d, home], seen=seen)
    assert not [x for x in seen.get("by_run") or [] if x["field"] == "finding_2"], seen


# ------------------------------------------------------------------ (b) the opening lines
def test_b_an_exact_run_of_the_opening_lines_proves_a_row_that_cites_the_first_clause(home, monkeypatch):
    rec, _d = _record(home)                                                              # clause cell: 'Clause 1 (preamble and Effective Date)'
    assert ("NO QUOTE", "finding_1") in _kinds(_quote_hits(home, rec))                   # held today
    monkeypatch.setenv(RUN, "1")
    assert ("NO QUOTE", "finding_1") not in _kinds(_quote_hits(home, rec))


def test_b_a_row_that_cites_another_clause_and_quotes_the_opening_lines_stays_held(home, monkeypatch):
    monkeypatch.setenv(RUN, "1")
    rec, _d = _record(home, cells={1: "Clause 6 (Effective Date)"})                      # b31 S23 a2: 'Line 6 (Effective Date)' (r48B1-nda-3 'line 5') is no clause label, so it is no hold; the clause word makes it one
    assert ("NO QUOTE", "finding_1") in _kinds(_quote_hits(home, rec))
    rec, _d = _record(home, cells={1: "6.2"})
    assert ("NO QUOTE", "finding_1") in _kinds(_quote_hits(home, rec))


def test_b_a_row_with_the_names_but_no_quotation_marks_stays_held_and_its_reason_says_where_the_words_are(home, monkeypatch):
    rec, _d = _record(home, f1=F1_NAMES, cells={1: "Preamble and Effective Date line"})   # r38B2-nda-1: the clause cell names no clause
    off = [x for x in _quote_hits(home, rec) if x["field"] == "finding_1"][0]
    assert off["says"] == "the row's clause cell names no clause of the documents read, and the row carries no exact words of one"
    monkeypatch.setenv(RUN, "1")
    on = [x for x in _quote_hits(home, rec) if x["field"] == "finding_1"][0]
    assert on["kind"] == "NO QUOTE"
    assert on["says"].startswith(off["says"] + "; the opening lines of nda.docx (from ")
    assert "above its first numbered clause) read: \"MUTUAL NON-DISCLOSURE AGREEMENT | Between Thistlewick Tidal Instruments LLC" in on["says"]
    assert "Effective Date: 14 December 2026." in on["says"]
    assert "the words of the opening lines may be quoted for the parties and the date" in on["fix"]


# ------------------------------------------------------------------ (c) a Not stated row
def test_c_the_reason_of_a_not_stated_row_is_as_before_with_the_switch_off(home):
    rec, _d = _record(home)
    h = [x for x in _quote_hits(home, rec) if x["field"] == "finding_14"][0]
    assert h["says"] == "the row carries no exact words of the documents"
    assert h["fix"].startswith("finding_14: give the clause number and, between double quotation marks, the words of the documents that decide")


def test_c_the_reason_states_what_the_proof_saw_and_what_to_put_right(home, monkeypatch):
    monkeypatch.setenv(SAYS, "1")
    rec, _d = _record(home)
    h = [x for x in _quote_hits(home, rec) if x["field"] == "finding_14"][0]
    assert h["says"] == ("the row reads Not stated, names clause 11 as the clause searched, and has no words between double quotation "
                         "marks; to show what was searched, put between double quotation marks 3 words or more in a row of a line of "
                         "clause 11, copied letter for letter, and say whether they state the row's subject")
    assert "keep what the row says was searched and add" in h["fix"]
    assert h["fix"].endswith("then say whether those words state the row's subject (the row reads Not stated if they do not); then fill again under a new name")
    assert "do not state the subject" not in h["fix"]
    rec, _d = _record(home, f14="Not stated. The agreement was searched; it states no address for notices for either party.")
    h = [x for x in _quote_hits(home, rec) if x["field"] == "finding_14"][0]
    assert h["says"] == ("the row reads Not stated and has no words between double quotation marks; to show what was searched, put between "
                         "double quotation marks 3 words or more in a row of one line of the clause searched (name that clause), copied "
                         "letter for letter, and say whether they state the row's subject")
    rec, _d = _record(home, f14='Not stated. Clause 11 was searched; it holds "entire agreement" and nothing on notices.')
    h = [x for x in _quote_hits(home, rec) if x["field"] == "finding_14"][0]
    assert "has words between double quotation marks, fewer than 3 in a row" in h["says"]


def test_c_the_rule_is_unchanged_a_not_stated_row_that_quotes_its_searched_clause_is_proved_with_or_without_the_switch(home, monkeypatch):
    rec, _d = _record(home, f14=F14_QUOTED)
    assert ("NO QUOTE", "finding_14") not in _kinds(_quote_hits(home, rec))
    monkeypatch.setenv(SAYS, "1")
    assert ("NO QUOTE", "finding_14") not in _kinds(_quote_hits(home, rec))
    rec, _d = _record(home, f14=F14)                                                     # no words: held either way
    assert ("NO QUOTE", "finding_14") in _kinds(_quote_hits(home, rec))


def test_c_a_row_that_does_not_read_not_stated_keeps_its_reason(home, monkeypatch):
    monkeypatch.setenv(SAYS, "1")
    monkeypatch.setenv(RUN, "0")
    rec, _d = _record(home, f6=F6_PARA)
    h = [x for x in _quote_hits(home, rec) if x["field"] == "finding_6"][0]
    assert h["says"] == "the row carries no exact words of clause 6.2"


def test_switches_off_every_hit_is_the_hit_of_before(home, monkeypatch):
    rec, _d = _record(home)
    before = _quote_hits(home, rec)
    monkeypatch.setenv(RUN, "0")
    monkeypatch.setenv(SAYS, "0")
    assert _quote_hits(home, rec) == before
    assert review_call.quote_run_on() is False and review_call.not_stated_says_on() is False


# ------------------------------------------------------------------ (d) row 11: a clause struck in full
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _redline_docx(path: Path) -> None:
    """The shape of the stored NDA: clause 6.2 kept, clause 7 and 7.1 struck in full by one author (values copied)."""
    A = 'w:id="%d" w:author="Leopold Brandvold-Achebe" w:date="2026-12-09T16:42:00Z"'
    body = (
        "<w:p><w:r><w:t>6.2 The Recipient's obligations continue for two (2) years.</w:t></w:r></w:p>"
        "<w:p><w:pPr><w:rPr><w:del %s/></w:rPr></w:pPr><w:del %s><w:r><w:delText>7. Non-Solicitation</w:delText></w:r></w:del></w:p>" % (A % 1, A % 2)
        + "<w:p><w:pPr><w:rPr><w:del %s/></w:rPr></w:pPr><w:del %s><w:r><w:delText>7.1 For twelve (12) months after the Effective Date, "
          "neither party will solicit for employment any employee of the other party.</w:delText></w:r></w:del></w:p>" % (A % 3, A % 4)
        + "<w:p><w:r><w:t>8. Remedies</w:t></w:r></w:p>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="%s"><w:body>%s</w:body></w:document>' % (W, body))


def test_d_the_clauses_a_tracked_change_strikes_in_full_are_found_by_the_files_own_record(tmp_path):
    p = tmp_path / "nda.docx"
    _redline_docx(p)
    st = job_chain.struck_clauses([str(p)], [tmp_path])
    assert st == {"nda.docx": {"7": True, "7.1": True}}, st
    assert job_chain.struck_under(st, ["7", "3"]) == [("nda.docx", "7"), ("nda.docx", "7.1")]
    assert job_chain.struck_under(st, ["6.2"]) == [] and job_chain.struck_clauses([], [tmp_path]) == {}


def test_d_the_fix_asks_clause_lines_say_which_are_struck():
    lines = ("  Clause 7 reads (nda.docx): 7. Non-Solicitation\n"
             "  Clause 7.1 reads (nda.docx): 7.1 For twelve (12) months after the Effective Date, neither party will solicit\n"
             "  Clause 6.2 reads (nda.docx): 6.2 The Recipient's obligations continue\n"
             "  Clause 7.1 reads (Lease, other.docx): 7.1 another document's line")
    got = job_chain.mark_struck_lines(lines, {"nda.docx": {"7": True, "7.1": True}}).splitlines()
    mark = "[struck out in full by a tracked change; the accepted text has no such line]"
    assert got[0] == "  Clause 7 reads (nda.docx) %s: 7. Non-Solicitation" % mark
    assert got[1].startswith("  Clause 7.1 reads (nda.docx) %s: 7.1 For twelve" % mark)
    assert got[2] == lines.splitlines()[2] and got[3] == lines.splitlines()[3]           # a live clause and another document's clause: unchanged


def test_d_the_row_block_names_a_pointed_clause_the_accepted_text_no_longer_has():
    whole = {"chars": 40, "cut": False, "rows": [
        {"title": "Non-solicitation", "pointed": ["7", "3"], "blocks": [{"file": "nda.docx", "label": "3", "kind": "named", "by": "x",
                                                                          "text": "3. Exclusions and Compelled Disclosure"}], "see": [], "dropped": []}]}
    before = job_chain._whole_text({}, whole)
    whole["rows"][0]["struck"] = [("nda.docx", "7"), ("nda.docx", "7.1")]
    after = job_chain._whole_text({}, whole)
    assert before.splitlines() == [x for x in after.splitlines() if not x.startswith("[clause ")]
    assert "[clause 7 of nda.docx struck out in full by a tracked change; the accepted text has no such line]" in after
    assert "[clause 7.1 of nda.docx struck out in full by a tracked change; the accepted text has no such line]" in after
    only = {"chars": 0, "cut": False, "rows": [{"title": "R", "pointed": ["7"], "blocks": [], "see": [], "dropped": [],
                                                  "struck": [("nda.docx", "7")]}]}
    assert "ROW R" in job_chain._whole_text({}, only)                                    # a row with nothing but the fact is not skipped


def test_d_the_switch_reader():
    assert job_chain.struck_shown_on({}) is False and job_chain.struck_shown_on({STRUCK: "1"}) is True
    assert job_chain.struck_shown_on({STRUCK: "0"}) is False
