"""12-23 (build 30, 'checked means the finding is right', JOB 1: the causes). Invented text only; no brain, no outside call.
A. A fact's figure of more than 60 characters is a STATEMENT, kept whole (never cut inside a word or a number) and every number in it is
   checked against its place (CRISSA_FACT_STATEMENT_WHOLE, 1 | 0). The firm's insurance standard (63 characters) used to be cut inside
   '$2,000,000' and the whole fact vanished.
E. Brackets after number words and up to two plain words restate the number ('two million dollars ($2,000,000)'), not a negative
   (CRISSA_NUM_WORDS_UNIT_BRACKET, 1 | 0).
B. The copied check really runs: the template is opened by its full path; a check that could not be made holds the file in mode 1 (a
   template of a kind the check reads: .xlsx .docx .md); document tables are read.
C1. The record's own template is never a source (CRISSA_REVIEW_TEMPLATE_NOT_SOURCE, report | 1 | 0)."""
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
from test_review_loop_20261214 import home, _bridge  # noqa: E402,F401  (the fixtures)
from crissa_bridge import helpers_call, job_chain, review_call  # noqa: E402

HEAD = ["#", "Checklist item", "Firm's standard position", "Clause reference", "Finding", "Note"]
STD3 = "Mutual indemnities; the client does not indemnify for the vendor's own fault, and the vendor covers third-party claims"   # 104+
INSURANCE = "Liability and errors-and-omissions cover of at least $2,000,000"                                                     # 63


def _unit(text: str, place: str = "Checklist!C5", file: str = "checklist.xlsx") -> dict:
    return {"file": file, "place": place, "text": text, "kind": "cell"}


# ------------------------------------------------------------------ A. the statement
def test_a_long_statement_is_kept_whole():
    assert len(STD3) > 100
    f, why = helpers_call.verify_fact({"fact": "Standard for row 3", "figure": STD3, "place": "Checklist!C5", "quote": STD3}, [_unit(STD3)])
    assert why == "" and f is not None
    assert f["figure"] == STD3 and f["kind"] == "statement" and "cut" not in f


def test_a_cut_inside_a_number_no_longer_drops_the_fact():
    assert len(INSURANCE) == 63
    f, why = helpers_call.verify_fact({"fact": "Insurance standard", "figure": INSURANCE, "place": "Checklist!C14", "quote": INSURANCE},
                                      [_unit(INSURANCE, "Checklist!C14")])
    assert why == "", why
    assert f["figure"] == INSURANCE and f["kind"] == "statement"


def test_a_statement_over_the_limit_is_cut_at_a_whole_word_and_marked():
    words = ["alpha%d" % i for i in range(60)]
    text = " ".join(words)                                                   # about 420 characters
    assert len(text) > 300
    f, why = helpers_call.verify_fact({"fact": "A long standard", "figure": text, "place": "Checklist!C5", "quote": " ".join(words[:20])},
                                      [_unit(text)])
    assert why == "" and f is not None, why
    fig = f["figure"]
    assert fig.endswith(" [...]") and len(fig) <= 240
    body = fig[:-len(" [...]")]
    assert text.startswith(body) and text[len(body)] == " "                 # ends before a space, never inside a word
    assert f["cut"] is True and f["kind"] == "statement"


def test_a_statement_is_never_cut_inside_a_number():
    text = "Cap of fees " + "x " * 100 + "and at least 1,234,567 dollars in total"
    f, _why = helpers_call.verify_fact({"fact": "A standard", "figure": text, "place": "Checklist!C5", "quote": "Cap of fees"}, [_unit(text)])
    assert f is not None
    body = f["figure"].replace(" [...]", "")
    assert not body.rstrip().endswith("1,234,56") and (body == text or text.startswith(body + " ") or text.startswith(body))
    assert all(tok in text.split() for tok in body.split())               # every token of the kept text is a whole token of the original


def test_every_number_of_a_statement_is_checked_against_its_place():
    page = "Rate 6.25% fixed; 30 years (360 monthly payments)"
    f, why = helpers_call.verify_fact({"fact": "Loan terms", "figure": "6.25% fixed; 25 years (360 monthly payments)", "place": "Terms!B2",
                                      "quote": "6.25% fixed"}, [_unit(page, "Terms!B2", "terms.xlsx")])
    assert f is None and "25" in why, why
    f2, why2 = helpers_call.verify_fact({"fact": "Loan terms", "figure": "6.25% fixed; 30 years (360 monthly payments)", "place": "Terms!B2",
                                        "quote": "6.25% fixed"}, [_unit(page, "Terms!B2", "terms.xlsx")])
    assert why2 == "" and f2 is not None


def test_a_number_of_the_cells_row_counts_for_a_further_number():
    units = [_unit("Cap of fees", "Fees!A3", "fees.xlsx"), _unit("12 months of fees; 3 months at least", "Fees!B3", "fees.xlsx")]
    f, why = helpers_call.verify_fact({"fact": "Cap", "figure": "Cap of fees: 12 months of fees; 3 months at least",
                                      "place": "Fees!B3", "quote": "12 months of fees"}, units)
    assert why == "" and f is not None


def test_a_short_figure_is_today_and_switch_0_is_today(monkeypatch):
    f, why = helpers_call.verify_fact({"fact": "Price", "figure": "$9,600,000", "place": "Terms!B2", "quote": "Price $9,600,000"},
                                      [_unit("Price $9,600,000", "Terms!B2", "t.xlsx")])
    assert f == {"fact": "Price", "figure": "$9,600,000", "file": "t.xlsx", "place": "Terms!B2", "quote": "Price $9,600,000"}
    monkeypatch.setenv("CRISSA_FACT_STATEMENT_WHOLE", "0")
    f0, why0 = helpers_call.verify_fact({"fact": "Standard for row 3", "figure": STD3, "place": "Checklist!C5", "quote": STD3}, [_unit(STD3)])
    assert f0 is not None and f0["figure"] == STD3[:60] and "kind" not in f0
    f1, why1 = helpers_call.verify_fact({"fact": "Insurance standard", "figure": INSURANCE, "place": "Checklist!C14", "quote": INSURANCE},
                                        [_unit(INSURANCE, "Checklist!C14")])
    assert f1 is None                                                   # today: the cut lands inside the number and the fact is refused


def test_the_facts_line_carries_the_whole_statement(tmp_path, monkeypatch):
    monkeypatch.setattr(job_chain, "HOME", tmp_path)
    f, _w = helpers_call.verify_fact({"fact": "Standard for row 3", "figure": STD3, "place": "Checklist!C5", "quote": STD3}, [_unit(STD3)])
    job_chain.save_facts("j1", [{"file": "checklist.xlsx", "facts": [f]}])
    d = job_chain._load("j1")
    assert d["docs"][0]["facts"][0]["kind"] == "statement"
    assert "= %s [Checklist!C5]" % STD3 in job_chain._facts_text(d)


# ------------------------------------------------------------------ E. brackets after number words and a unit
def test_brackets_after_number_words_and_a_unit_restate():
    sent = "The vendor shall carry cover of not less than two million dollars ($2,000,000) per claim"
    assert [v for v, _d, _r in review_call.numbers(sent)] == [2000000.0]
    units = [{"file": "msa.docx", "place": "line 133", "text": sent, "kind": "line"}]
    assert review_call.find_number(2000000.0, 0, units, "$2,000,000") is not None
    f, why = helpers_call.verify_fact({"fact": "Cover in the contract", "figure": "$2,000,000", "place": "line 133", "quote": "not less than two million dollars"},
                                      units)
    assert why == "" and f["figure"] == "$2,000,000"


def test_brackets_that_stay_negative():
    assert review_call.numbers("(46,800)")[0][0] == -46800.0
    assert review_call.numbers("a charge of 0.75% of loan amount ($46,800)")[-1][0] == -46800.0
    assert review_call.numbers("five hundred (500) days")[0][0] == 500.0         # the old rule, number words right before


def test_the_bracket_switch_0_is_today(monkeypatch):
    monkeypatch.setenv("CRISSA_NUM_WORDS_UNIT_BRACKET", "0")
    assert review_call.numbers("two million dollars ($2,000,000) per claim")[0][0] == -2000000.0


# ------------------------------------------------------------------ B. the copied check runs
def _issue_rows(n=2):
    std = {1: "Initial term of no more than 3 years", 2: "Non-renewal notice window of no more than 60 days before the term ends"}
    return [HEAD] + [[str(i), "Item %d" % i, std[i], "{{clause_%d}}" % i, "{{finding_%d}}" % i, "{{note_%d}}" % i] for i in range(1, n + 1)], std


def _vals(**kw) -> dict:
    v = {}
    for i in (1, 2):
        v["clause_%d" % i] = "Clause %s" % "AB"[i - 1]
        v["finding_%d" % i] = "The vendor draft differs here (clause %s)" % "AB"[i - 1]
        v["note_%d" % i] = "Check with the partner"
    v.update(kw)
    return v


def _fill_review(home: Path, template: Path, values: dict, out="issues") -> tuple[str, dict]:
    o = _bridge("fill_template", {"template_path": str(template), "output_name": out, "values": values})
    assert "Wrote" in o, o
    draft = [p.name for p in (home / "outputs").glob(out + "-DRAFT.*") if not p.name.endswith(".json")][0]
    res = _bridge("review_deliverable", {"deliverable": draft})
    rec = json.loads((home / "outputs" / (Path(draft).stem + ".review.json")).read_text())
    return res, rec


def test_the_copied_check_runs_for_a_template_in_a_project_folder(home, monkeypatch):
    rows, std = _issue_rows()
    t = home / "documents" / "Projects" / "Matter" / "issue.xlsx"
    t.parent.mkdir(parents=True)
    RL._xlsx(t, {"Issues": rows})
    monkeypatch.delenv("CRISSA_REVIEW_COPIED", raising=False)
    res, rec = _fill_review(home, t, _vals(finding_1=std[1]))
    assert "copied_check" not in rec, rec.get("copied_check")
    assert rec["copied_would"] == ["finding_1"]
    assert rec["template_path"].endswith("Projects/Matter/issue.xlsx")


def test_a_check_not_made_holds_the_file_in_mode_1(home, monkeypatch):
    rows, std = _issue_rows()
    t = home / "documents" / "issue.xlsx"
    RL._xlsx(t, {"Issues": rows})
    monkeypatch.setenv("CRISSA_REVIEW_COPIED", "1")
    o = _bridge("fill_template", {"template_path": str(t), "output_name": "gone", "values": _vals()})
    assert "Wrote" in o, o
    t.unlink()
    res = _bridge("review_deliverable", {"deliverable": "gone-DRAFT.xlsx"})
    assert res.startswith("REVIEW FAILED"), res
    assert "CHECK NOT MADE: the template issue.xlsx - could not be opened again, so no field was compared with it" in res
    rec = json.loads((home / "outputs" / "gone-DRAFT.review.json").read_text())
    assert rec["last_flags"] == ["CHECK NOT MADE: the template issue.xlsx could not be opened again, so no field was compared with it"]
    assert not (home / "outputs" / "gone-CHECKED.xlsx").exists()


def test_a_check_not_made_is_named_in_report(home, monkeypatch):
    rows, std = _issue_rows()
    t = home / "documents" / "issue.xlsx"
    RL._xlsx(t, {"Issues": rows})
    monkeypatch.delenv("CRISSA_REVIEW_COPIED", raising=False)
    o = _bridge("fill_template", {"template_path": str(t), "output_name": "gone", "values": _vals()})
    assert "Wrote" in o, o
    t.unlink()
    res = _bridge("review_deliverable", {"deliverable": "gone-DRAFT.xlsx"})
    rec = json.loads((home / "outputs" / "gone-DRAFT.review.json").read_text())
    assert res.startswith("REVIEW PASSED") or ("1 problem(s)" in res and "no quotation proved" in res), res  # 27 Dec: a words-only list with no quotation traced is a draft by the nothing-traced rule; this test is about something else
    assert rec["copied_check"].startswith("not made:") and rec["copied_would_hold"] is True


def test_a_template_kind_the_check_does_not_read_is_a_note_not_a_failure(home, monkeypatch):
    t = home / "documents" / "t.txt"
    t.write_text("Standard text of the firm here.\nFinding: {{finding_1}}\n", encoding="utf-8")
    monkeypatch.setenv("CRISSA_REVIEW_COPIED", "1")
    res, rec = _fill_review(home, t, {"finding_1": "The vendor draft differs here"}, out="plain")
    assert res.startswith("REVIEW PASSED") or ("1 problem(s)" in res and "no quotation proved" in res), res  # 27 Dec: a words-only list with no quotation traced is a draft by the nothing-traced rule; this test is about something else
    assert rec["copied_check"].startswith("not made: no rows to compare") and "copied_would_hold" not in rec


def _docx_table(rows: list) -> str:
    def cell(x):
        return "<w:tc><w:p><w:r><w:t>%s</w:t></w:r></w:p></w:tc>" % x
    return "<w:tbl>%s</w:tbl>" % "".join("<w:tr>%s</w:tr>" % "".join(cell(c) for c in r) for r in rows)


def test_a_document_table_row_that_only_repeats_is_flagged_docx(home, monkeypatch):
    t = home / "documents" / "issue.docx"
    RL._docx(t, _docx_table([["Item", "Firm's standard position", "Finding"],
                             ["Term", "Initial term of no more than 3 years", "{{finding_1}}"]]))
    monkeypatch.setenv("CRISSA_REVIEW_COPIED", "1")
    res, rec = _fill_review(home, t, {"finding_1": "Initial term of no more than 3 years"})
    assert res.startswith("REVIEW FAILED"), res
    assert "COPIED: finding_1" in res and "Firm's standard position" in res
    monkeypatch.setenv("CRISSA_REVIEW_COPIED", "report")
    res2, rec2 = _fill_review(home, t, {"finding_1": "Initial term of no more than 3 years"}, out="issues2")
    assert rec2["copied_would"] == ["finding_1"]


def test_a_document_table_row_that_only_repeats_is_flagged_md(home, monkeypatch):
    t = home / "documents" / "issue.md"
    t.write_text("| Item | Firm's standard position | Finding |\n| --- | --- | --- |\n"
                 "| Term | Initial term of no more than 3 years | {{finding_1}} |\n", encoding="utf-8")
    monkeypatch.setenv("CRISSA_REVIEW_COPIED", "1")
    res, rec = _fill_review(home, t, {"finding_1": "Initial term of no more than 3 years"})
    assert res.startswith("REVIEW FAILED"), res
    assert "COPIED: finding_1" in res
    res3, rec3 = _fill_review(home, t, {"finding_1": "The vendor draft says 5 years, clause B"}, out="issues3")
    assert "COPIED" not in res3 and rec3.get("copied_would") == []


def test_the_kits_compare_template_is_opened_from_its_own_folder(home, monkeypatch, tmp_path):
    monkeypatch.setattr(job_chain, "HOME", tmp_path / "kit")
    job_chain._ensure_compare_template()
    p = job_chain._compare_dir() / job_chain.COMPARE_NAME
    m, note = review_call.copied_map(str(p), ["recommendation"], roots=[home / "documents"])
    assert not note.startswith("the template could not be opened"), note
    other = tmp_path / "elsewhere"
    other.mkdir()
    (other / job_chain.COMPARE_NAME).write_text("x", encoding="utf-8")
    m2, note2 = review_call.copied_map(str(other / job_chain.COMPARE_NAME), ["recommendation"], roots=[home / "documents"])
    assert note2.startswith("the template could not be opened")           # only the kit's own folder is added, nowhere else


# ------------------------------------------------------------------ C1. the record's own template is no source
def _own_template(home: Path) -> Path:
    t = home / "documents" / "tmpl.xlsx"
    RL._xlsx(t, {"S": [["Item", "Standard", "Finding"], ["Cover", "At least $2,000,000 of cover required", "{{finding_7}}"]]})
    return t


def test_the_records_own_template_is_not_a_source(home, monkeypatch):
    t = _own_template(home)
    _bridge("read_document", {"path": str(t)})
    val = {"finding_7": "Cover of at least $2,000,000 is what the form requires"}
    monkeypatch.delenv("CRISSA_REVIEW_TEMPLATE_NOT_SOURCE", raising=False)
    res, rec = _fill_review(home, t, val, out="own")
    assert res.startswith("REVIEW PASSED") or ("1 problem(s)" in res and "no quotation proved" in res), res  # 27 Dec: a words-only list with no quotation traced is a draft by the nothing-traced rule; this test is about something else                                # report: traced as today ...
    assert rec["template_source_would"] == ["finding_7"]                      # ... and the record says so
    monkeypatch.setenv("CRISSA_REVIEW_TEMPLATE_NOT_SOURCE", "1")
    res1, rec1 = _fill_review(home, t, val, out="own1")
    assert res1.startswith("REVIEW FAILED") and "finding_7" in res1, res1
    monkeypatch.setenv("CRISSA_REVIEW_TEMPLATE_NOT_SOURCE", "0")
    res0, rec0 = _fill_review(home, t, val, out="own0")
    assert (res0.startswith("REVIEW PASSED") or "no quotation proved" in res0) and "template_source_would" not in rec0


def test_source_units_names_the_form_itself(home, monkeypatch):
    t = _own_template(home)
    reads = [{"path": str(t), "sheet": None, "page_start": None, "page_end": None}]
    monkeypatch.setenv("CRISSA_REVIEW_TEMPLATE_NOT_SOURCE", "1")
    units, notes = review_call.source_units(reads, template_path=str(t))
    assert units == [] and any("is the form itself" in n for n in notes)
    monkeypatch.setenv("CRISSA_REVIEW_TEMPLATE_NOT_SOURCE", "report")
    units, notes = review_call.source_units(reads, template_path=str(t))
    assert units and any("is the form itself" in n for n in notes)
