"""12-24 (build 31, fix-rows; the foreman's round r31f, Harborview issue list). Invented text only; a stand-in brain, no port.
The fault: a held draft's fix line told the brain to 'fill again under a new name'; the job then re-filled every row and re-rolled the
ones that were right (flags by file 14 -> 1 -> 28 -> 8; only 2 of 6 runs reached CHECKED).

CRISSA_FILL_FIX_ROWS (code default 0 = a whole new fill, as before; 1 = the row-fix road): a fill asked for a template whose LATEST record in
the outputs folder is a DRAFT held with reasons that name rows repairs ONLY those rows: one ask carries the named fields with the checker's
reason and the documents' own lines; the answer replaces the named rows by code; every other row is the held draft's, letter for letter;
two rounds a file; an empty answer keeps the held value."""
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
from test_job_chain_20261216 import jc, _run  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain, review_call  # noqa: E402

ARGS = {"jobs": [{"document": "msa.docx", "brief": "terms"}], "template": "issues.xlsx", "output_name": "il"}
BARE = {"finding_4": "Does not meet. The Client indemnifies the Vendor in every case, so the indemnity is not mutual.",
        "finding_6": "Does not meet. The payment terms conflict.",
        "finding_8": "Meets. Confidentiality survives five years."}          # three rows of the five with no words of the clause: NO QUOTE


def _brain(d: Path, fills: list, fixes: list, first: dict, answers: list):
    def brain(messages, *, timeout, max_tokens):
        s, u = messages[0]["content"], messages[1]["content"]
        if s.startswith("You are a careful reader"):
            if "DOCUMENT: msa.docx" in u:
                return json.dumps({"facts": LQ._shape(d), "calcs": [], "not_found": []})
            return json.dumps({"facts": [], "calcs": [], "not_found": []})
        if s.startswith("You prepare the calculations"):
            return json.dumps({"calcs": []})
        if s.startswith("You sort the fields"):
            return json.dumps({"remark": []})
        if "FIX THESE ROWS" in u:
            fixes.append((s, u, max_tokens))
            return json.dumps({"values": answers.pop(0) if answers else {}})
        fills.append((s, u, max_tokens))
        return json.dumps({"values": first})
    return brain


@pytest.fixture()
def law(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")
    monkeypatch.setenv("CRISSA_FILL_REPAIR_SEES", "1")        # as the kit ships it
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    monkeypatch.setenv("CRISSA_REVIEW_CLAUSE_CELL", "1")
    LQ._issues(jc)
    RL._docx(jc / "documents" / "msa.docx", "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln for ln in NS.MSA))
    return jc


def _go(jc, monkeypatch, first=None, answers=None, args=None):
    fills, fixes = [], []
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(jc / "documents", fills, fixes, first or dict(LQ._values(), **BARE), answers if answers is not None else []))
    jid, st = _run(dict(args or ARGS))
    side = json.loads((jc / "jobs" / (jid + ".chain.json")).read_text())
    return fills, fixes, side, st


def _rec(jc, name):
    return json.loads((jc / "outputs" / name).read_text())


def _vals(rec) -> dict:
    return {f["name"]: f["value"] for f in rec["fields"]}


def _first(law, monkeypatch):
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    fills, fixes, side, st = _go(law, monkeypatch)
    rec = _rec(law, side["written"]["name"].rsplit(".", 1)[0] + ".review.json")
    return rec, side


# ------------------------------------------------------------------ the held draft the road starts from
def test_the_first_fill_is_held_with_the_three_named_rows(law, monkeypatch):
    rec, _side = _first(law, monkeypatch)
    assert rec["status"] == "DRAFT" and rec["reviews"] == 1
    assert sorted(r["field"] for r in rec["last_reasons"]) == ["finding_4", "finding_6", "finding_8"]
    assert {r["kind"] for r in rec["last_reasons"]} == {"NO QUOTE"}


def test_the_fix_ask_names_exactly_the_held_rows_and_carries_their_clause_lines(law, monkeypatch):
    held, _s = _first(law, monkeypatch)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    fills2 = LQ._values()
    answers = [{"finding_4": LQ.BAR["finding_4"], "finding_6": LQ.BAR["finding_6"], "finding_8": LQ.BAR["finding_8"]}]
    fills, fixes, side, st = _go(law, monkeypatch, first=dict(fills2, finding_3="A WHOLE NEW FILL WOULD WRITE THIS"), answers=answers)
    assert fills == [] and len(fixes) == 1                         # no whole fill: one row-fix ask
    s, u, mt = fixes[0]
    assert s.startswith(job_chain.fill_system()[:40]) and mt == job_chain.FILL_QUOTE_TOKENS
    head = u.split("\n", 1)[0]
    assert all(f in head for f in ("finding_4", "finding_6", "finding_8")) and "finding_3" not in head and "finding_7" not in head
    assert u.count("\n- finding_") == 3
    assert "The checker: NO QUOTE - the row carries no exact words of clause 11.1" in u
    assert "Clause 11.1 reads (msa.docx): " + LQ.L11 in u
    assert "Clause 6.2 reads (msa.docx): " in u and "Clause 7.1 reads (msa.docx): " in u
    assert job_chain.WORDS_HEAD not in u                           # the whole words block is not re-sent
    assert "FIX THESE ROWS" in u and len(u) < 4000
    # the new file differs from the held one in those three rows only
    new = _rec(law, side["written"]["name"].rsplit(".", 1)[0] + ".review.json")
    a, b = _vals(held), _vals(new)
    assert sorted(k for k in a if a[k] != b[k]) == ["finding_4", "finding_6", "finding_8"]
    assert b["finding_3"] == a["finding_3"] and b["note_7"] == a["note_7"]          # every other row letter for letter
    assert new["fix_rows"]["round"] == 1 and new["fix_rows"]["from"] == held["output"].rsplit(".", 1)[0]
    # the check ran on it, and it is clean now
    assert new["reviews"] == 1 and new["last_reasons"] == [] and "checked copy" in new["status"]
    res = st["steps"][-1]["result"]
    assert "Row fix 1 of 2: 3 of 3 held rows rewritten" in res and "0 still as held" in res
    assert st["line"].startswith("Done: the issues is a new draft made from ") and "3 of the 3 rows the checker held were rewritten" in st["line"]


def test_an_answer_that_blanks_or_omits_a_named_row_keeps_its_held_value(law, monkeypatch):
    held, _s = _first(law, monkeypatch)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    answers = [{"finding_4": LQ.BAR["finding_4"], "finding_6": "   ", "finding_3": "AN ASKED-FOR-NOTHING ROW"}]        # 6 blank, 8 omitted, 3 unnamed
    fills, fixes, side, st = _go(law, monkeypatch, answers=answers)
    new = _rec(law, side["written"]["name"].rsplit(".", 1)[0] + ".review.json")
    a, b = _vals(held), _vals(new)
    assert b["finding_4"] == LQ.BAR["finding_4"]
    assert b["finding_6"] == a["finding_6"] and b["finding_8"] == a["finding_8"] and b["finding_3"] == a["finding_3"]
    assert "1 of 3 held rows rewritten" in st["steps"][-1]["result"] and "2 still as held (finding_6, finding_8)" in st["steps"][-1]["result"]
    assert side["fix_rows"]["refused"] == ["finding_3"]
    assert sorted(r["field"] for r in new["last_reasons"]) == ["finding_6", "finding_8"]       # the checker still names them


def test_two_rounds_a_file_and_then_it_stays_a_draft_naming_the_rows(law, monkeypatch):
    _first(law, monkeypatch)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    useless = {"finding_4": BARE["finding_4"] + " Again.", "finding_6": BARE["finding_6"] + " Again.", "finding_8": BARE["finding_8"] + " Again."}
    _f, fixes1, side1, _st = _go(law, monkeypatch, answers=[dict(useless)])
    assert len(fixes1) == 1
    _f, fixes2, side2, _st = _go(law, monkeypatch, answers=[{k: v + " Twice." for k, v in useless.items()}])
    assert len(fixes2) == 1
    rec2 = _rec(law, side2["written"]["name"].rsplit(".", 1)[0] + ".review.json")
    assert rec2["fix_rows"]["round"] == 2 and rec2["status"] == "DRAFT"
    before = sorted(p.name for p in (law / "outputs").iterdir())
    fills3, fixes3, _s3, st3 = _go(law, monkeypatch, answers=[dict(useless)])
    assert fixes3 == [] and fills3 == []                             # no third try, no whole fill
    assert "still a DRAFT after 2 row-fix rounds" in json.dumps(st3)
    assert "Rows still held: finding_4, finding_6, finding_8" in json.dumps(st3)
    assert sorted(p.name for p in (law / "outputs").iterdir()) == before          # nothing new was written


def test_with_the_switch_off_the_old_road_runs_a_whole_new_fill(law, monkeypatch):
    _first(law, monkeypatch)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "0")
    fills, fixes, side, _st = _go(law, monkeypatch, first=dict(LQ._values(), **BARE))
    assert len(fills) == 1 and fixes == [] and "fix_rows" not in side
    assert "FIX THESE ROWS" not in fills[0][1] and fills[0][1].startswith("FIELDS: ") and "finding_3" in fills[0][1].split("\n", 1)[0]
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    fills, fixes, _side, _st = _go(law, monkeypatch, first=dict(LQ._values(), **BARE))
    assert len(fills) == 1 and fixes == []                             # the code default is 0


def test_a_latest_draft_that_is_checked_starts_a_fresh_fill(law, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    fills, fixes, side, _st = _go(law, monkeypatch, first=LQ._values())          # the first fill is clean: CHECKED
    assert len(fills) == 1 and fixes == []
    fills, fixes, side, _st = _go(law, monkeypatch, first=LQ._values())          # nothing held: a whole fill again
    assert len(fills) == 1 and fixes == []


def test_every_row_named_runs_the_same_road_with_each_clauses_lines(law, monkeypatch):
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    allbare = dict(LQ._values(), **{k: "Does not meet. No words." for k in ("finding_3", "finding_4", "finding_6", "finding_7", "finding_8")})
    _f, _x, side, _st = _go(law, monkeypatch, first=allbare)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    fills, fixes, side, _st = _go(law, monkeypatch, answers=[{k: v for k, v in LQ.BAR.items() if k.startswith("finding")}])
    assert fills == [] and len(fixes) == 1
    assert "Clause 12.1 reads (msa.docx): " in fixes[0][1] and "Clause 11.1 reads (msa.docx): " in fixes[0][1]


# ------------------------------------------------------------------ the checker's fix lines
def test_the_checkers_fix_lines_stop_saying_fill_again_under_a_new_name_when_the_road_is_on(law, monkeypatch):
    held, _s = _first(law, monkeypatch)
    old = " ".join(held["last_fixes"])
    assert "fill again under a new name" in old
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    assert "under a new name" not in review_call.row_fix_words(old)
    assert "only the rows named here are rewritten" in review_call.row_fix_words(old)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "0")
    assert review_call.row_fix_words(old) == old


def test_the_checker_writes_the_new_wording_into_its_fix_lines_when_on(law, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    fills, fixes, side, _st = _go(law, monkeypatch)
    rec = _rec(law, side["written"]["name"].rsplit(".", 1)[0] + ".review.json")
    assert rec["last_fixes"] and not any("under a new name" in x for x in rec["last_fixes"])


def test_a_job_that_did_not_keep_the_documents_words_fills_whole_even_with_a_held_draft_20261224(law, monkeypatch):
    """(the foreman) the row-fix road is a clause list's: where the job is not a quote job (a finance sheet), a held draft is filled whole, as before."""
    _first(law, monkeypatch)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    monkeypatch.setattr(job_chain, "quote_job", lambda *a, **k: False)
    fills, fixes, side, _st = _go(law, monkeypatch, first=dict(LQ._values(), **BARE))
    assert "fix_rows" not in side and fills and not any("FIX THESE ROWS" in f[1] for f in fills)


# ------------------------------------------------------------------ units
def test_row_field_reads_the_name_a_reason_gives():
    fl = ["clause_1", "finding_1"]
    assert job_chain._row_field("finding_1", fl) == "finding_1"
    assert job_chain._row_field("clause_1 has 3.1 inside its text", fl) == "clause_1"
    assert job_chain._row_field("calculation 2", fl) == "" and job_chain._row_field("", fl) == ""


def test_the_switch_reader_and_its_default():
    assert job_chain.fix_rows_on({}) is False and job_chain.fix_rows_on({"CRISSA_FILL_FIX_ROWS": "1"}) is True
    assert job_chain.fix_rows_on({"CRISSA_FILL_FIX_ROWS": "0"}) is False
    assert review_call.fix_rows_on({}) is False and review_call.fix_rows_on({"CRISSA_FILL_FIX_ROWS": "on"}) is True
